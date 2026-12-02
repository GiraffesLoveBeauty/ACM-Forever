package com.giraffeslovebeauty.acmforever;

import java.io.*;
import java.net.*;
import java.security.cert.Certificate;
import java.util.Arrays;
import javax.net.ssl.*;
import org.junit.Test;
import static org.junit.Assert.*;

public class BusinessConnectionsTest {
    @Test public void compatibilityIsLimitedToTheExactHttpsOrigin()throws Exception {
        for(String address:new String[]{"https://acm.cjluacmpanle.top/","https://ACM.CJLUACMPANLE.TOP:443/api/auth/me"})assertTrue(BusinessConnections.affected(new URL(address)));
        for(String address:new String[]{"http://acm.cjluacmpanle.top/","https://acm.cjluacmpanle.top:8443/","https://acm.cjluacmpanle.top.example.invalid/","https://custom.invalid/","https://user@acm.cjluacmpanle.top/","https://gitee.com/","https://cjluacmpanel.tail1b9e55.ts.net/"})assertFalse(address,BusinessConnections.affected(new URL(address)));
    }
    @Test public void originSelectionDoesNotChangeTheHostnameVerifier()throws Exception {
        for(String host:new String[]{"acm.cjluacmpanle.top","custom.invalid","gitee.com"}) {
            final FakeHttps[] opened={null};URL address=new URL(null,"https://"+host+"/api/auth/me",new URLStreamHandler(){protected URLConnection openConnection(URL u){return opened[0]=new FakeHttps(u);}});
            HttpURLConnection result=BusinessConnections.open(address);FakeHttps connection=opened[0];
            assertSame(connection,result);assertSame(connection.originalVerifier,connection.getHostnameVerifier());
            assertEquals(host.equals("acm.cjluacmpanle.top"),connection.getSSLSocketFactory() instanceof BusinessConnections.HandshakeFactory);
            if(!host.equals("acm.cjluacmpanle.top"))assertSame(connection.originalFactory,connection.getSSLSocketFactory());
        }
    }
    @Test public void sharesTheFactoryForTheSameSystemProviderToPreserveHttpsPooling()throws Exception {
        URLStreamHandler handler=new URLStreamHandler(){protected URLConnection openConnection(URL u){return new FakeHttps(u);}};
        HttpsURLConnection first=(HttpsURLConnection)BusinessConnections.open(new URL(null,"https://acm.cjluacmpanle.top/health",handler));
        HttpsURLConnection second=(HttpsURLConnection)BusinessConnections.open(new URL(null,"https://acm.cjluacmpanle.top/api/auth/me",handler));
        assertSame(first.getSSLSocketFactory(),second.getSSLSocketFactory());
    }
    @Test public void preservesAllCiphertextAcrossSmallAndOffsetWrites()throws Exception {
        byte[] expected=new byte[4000];for(int i=0;i<expected.length;i++)expected[i]=(byte)i;
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();BusinessConnections.FirstFlightStream out=new BusinessConnections.FirstFlightStream(bytes);
        out.write(expected,0,3);out.write(expected[3]);out.write(expected,4,0);out.write(expected,4,expected.length-4);out.flush();
        assertArrayEquals(expected,bytes.toByteArray());
    }
    @Test public void singleByteWritesPreserveOrderAndZeroLengthWritesDoNothing()throws Exception {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();BusinessConnections.FirstFlightStream out=new BusinessConnections.FirstFlightStream(bytes);
        out.write(new byte[0],0,0);for(int i=0;i<20;i++)out.write(i);byte[] expected=new byte[20];for(int i=0;i<20;i++)expected[i]=(byte)i;
        assertArrayEquals(expected,bytes.toByteArray());
        assertThrows(IndexOutOfBoundsException.class,()->out.write(expected,-1,1));
        assertThrows(IndexOutOfBoundsException.class,()->out.write(expected,10,11));
    }
    @Test public void cancellationPreservesTheInterruptAndDoesNotSendTheRemainder()throws Exception {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();BusinessConnections.FirstFlightStream out=new BusinessConnections.FirstFlightStream(bytes);
        Thread.currentThread().interrupt();
        try {assertThrows(InterruptedIOException.class,()->out.write(new byte[128]));assertTrue(Thread.currentThread().isInterrupted());assertEquals(8,bytes.size());}
        finally {Thread.interrupted();}
    }
    @Test public void nonBusinessTlsSocketsAreDelegatedWithoutWrapping()throws Exception {
        FakeFactory provider=new FakeFactory();BusinessConnections.HandshakeFactory factory=new BusinessConnections.HandshakeFactory(provider);FakeSocket socket=new FakeSocket();
        assertSame(socket,factory.createSocket(socket,"custom.invalid",443,false));assertFalse(socket.tcpNoDelay);assertFalse(socket.closed);
        assertArrayEquals(provider.getDefaultCipherSuites(),factory.getDefaultCipherSuites());assertArrayEquals(provider.getSupportedCipherSuites(),factory.getSupportedCipherSuites());
    }
    @Test public void systemProviderGetsTheOriginalHostnameAndAutoClose()throws Exception {
        FakeFactory provider=new FakeFactory();BusinessConnections.HandshakeFactory factory=new BusinessConnections.HandshakeFactory(provider);FakeSocket socket=new FakeSocket();
        Socket wrapped=factory.createSocket(socket,"acm.cjluacmpanle.top",443,true);
        assertEquals("acm.cjluacmpanle.top",provider.host);assertTrue(provider.autoClose);assertTrue(socket.tcpNoDelay);
        assertSame(socket.getInputStream(),wrapped.getInputStream());wrapped.getOutputStream().write(new byte[]{22,3,1,0,40,1,0,0,36,3,3});
        assertArrayEquals(new byte[]{22,3,1,0,40,1,0,0,36,3,3},socket.output.toByteArray());wrapped.close();assertTrue(socket.closed);
    }
    @Test public void failedLayerCreationClosesOnlyOwnedSockets()throws Exception {
        for(boolean autoClose:new boolean[]{true,false}){
            FakeFactory provider=new FakeFactory();provider.failure=true;FakeSocket socket=new FakeSocket();
            assertThrows(IOException.class,()->new BusinessConnections.HandshakeFactory(provider).createSocket(socket,"acm.cjluacmpanle.top",443,autoClose));assertEquals(autoClose,socket.closed);
        }
    }
    private static final class FakeHttps extends HttpsURLConnection {
        final SSLSocketFactory originalFactory;final HostnameVerifier originalVerifier;
        FakeHttps(URL url){super(url);originalFactory=getSSLSocketFactory();originalVerifier=getHostnameVerifier();}
        public String getCipherSuite(){return "synthetic";}
        public Certificate[] getLocalCertificates(){return null;}
        public Certificate[] getServerCertificates(){return null;}
        public void disconnect(){}public boolean usingProxy(){return false;}public void connect(){}
    }
    private static final class FakeSocket extends Socket {
        final ByteArrayOutputStream output=new ByteArrayOutputStream();final InputStream input=new ByteArrayInputStream(new byte[0]);boolean closed,tcpNoDelay;
        public InputStream getInputStream(){return input;}public OutputStream getOutputStream(){return output;}
        public void setTcpNoDelay(boolean value){tcpNoDelay=value;}public void close(){closed=true;}
    }
    private static final class FakeFactory extends SSLSocketFactory {
        boolean failure,autoClose;String host;
        public String[] getDefaultCipherSuites(){return new String[]{"TLS_TEST_DEFAULT"};}
        public String[] getSupportedCipherSuites(){return new String[]{"TLS_TEST_DEFAULT","TLS_TEST_OTHER"};}
        public Socket createSocket(Socket socket,String host,int port,boolean autoClose)throws IOException{this.host=host;this.autoClose=autoClose;if(failure)throw new IOException("synthetic provider failure");return socket;}
        public Socket createSocket(String host,int port)throws IOException{throw new IOException("unused");}
        public Socket createSocket(String host,int port,InetAddress local,int localPort)throws IOException{throw new IOException("unused");}
        public Socket createSocket(InetAddress host,int port)throws IOException{throw new IOException("unused");}
        public Socket createSocket(InetAddress host,int port,InetAddress local,int localPort)throws IOException{throw new IOException("unused");}
    }
}
