package com.giraffeslovebeauty.acmforever;

import java.io.*;
import java.net.*;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocketFactory;

/** Keep system TLS/hostname verification; separate the first flight on the affected ingress. */
final class BusinessConnections {
    private static final String HOST="acm.cjluacmpanle.top";
    private static HandshakeFactory cachedFactory;
    private BusinessConnections() { }

    static HttpURLConnection open(URL address)throws IOException {
        HttpURLConnection connection=(HttpURLConnection)address.openConnection();
        if(connection instanceof HttpsURLConnection&&affected(address)) {
            HttpsURLConnection secure=(HttpsURLConnection)connection;
            secure.setSSLSocketFactory(factory(secure.getSSLSocketFactory()));
        }
        return connection;
    }
    // HTTPS pools key connections by factory identity. Reuse the wrapper so this
    // compatibility path does not force a fresh TCP/TLS connection for every read.
    private static synchronized HandshakeFactory factory(SSLSocketFactory provider) {
        if(cachedFactory==null||cachedFactory.delegate!=provider)cachedFactory=new HandshakeFactory(provider);
        return cachedFactory;
    }
    static boolean affected(URL address) {
        return "https".equalsIgnoreCase(address.getProtocol())&&HOST.equalsIgnoreCase(address.getHost())
                &&(address.getPort()==-1||address.getPort()==443)&&address.getUserInfo()==null;
    }

    static final class HandshakeFactory extends SSLSocketFactory {
        private final SSLSocketFactory delegate;
        HandshakeFactory(SSLSocketFactory delegate){this.delegate=delegate;}
        public String[] getDefaultCipherSuites(){return delegate.getDefaultCipherSuites();}
        public String[] getSupportedCipherSuites(){return delegate.getSupportedCipherSuites();}
        public Socket createSocket()throws IOException {
            SocketException failure=new SocketException("Unconnected sockets not implemented");
            failure.initCause(new UnsupportedOperationException());throw failure;
        }
        public Socket createSocket(Socket socket,String host,int port,boolean autoClose)throws IOException {
            if(!HOST.equalsIgnoreCase(host)||port!=443)return delegate.createSocket(socket,host,port,autoClose);
            try{return delegate.createSocket(new FirstFlightSocket(socket),host,port,autoClose);}
            catch(IOException|RuntimeException failure){if(autoClose)try{socket.close();}catch(IOException ignored){}throw failure;}
        }
        public Socket createSocket(String host,int port)throws IOException{return createSocket(new Socket(host,port),host,port,true);}
        public Socket createSocket(String host,int port,InetAddress local,int localPort)throws IOException{return createSocket(new Socket(host,port,local,localPort),host,port,true);}
        public Socket createSocket(InetAddress host,int port)throws IOException{return createSocket(host.getHostName(),port);}
        public Socket createSocket(InetAddress host,int port,InetAddress local,int localPort)throws IOException{return createSocket(host.getHostName(),port,local,localPort);}
    }

    /** Ciphertext only. Never retries an HTTP request or changes a TLS record's bytes. */
    static final class FirstFlightStream extends FilterOutputStream {
        private int prefix;private boolean paused;
        FirstFlightStream(OutputStream out){super(out);}
        @Override public synchronized void write(int value)throws IOException{write(new byte[]{(byte)value},0,1);}
        @Override public synchronized void write(byte[] bytes,int offset,int length)throws IOException {
            if(offset<0||length<0||offset>bytes.length-length)throw new IndexOutOfBoundsException();
            if(length==0)return;
            if(prefix<8){int count=Math.min(8-prefix,length);out.write(bytes,offset,count);prefix+=count;offset+=count;length-=count;}
            if(prefix==8&&!paused){
                out.flush();
                try{Thread.sleep(80);}catch(InterruptedException interrupted){Thread.currentThread().interrupt();throw new InterruptedIOException("TLS handshake cancelled");}
                paused=true;
            }
            if(length>0)out.write(bytes,offset,length);
        }
    }

    /** The TLS provider still owns encryption, certificate validation, SNI and its SSLSession. */
    private static final class FirstFlightSocket extends Socket {
        private final Socket socket;private OutputStream output;
        FirstFlightSocket(Socket socket)throws SocketException{this.socket=socket;socket.setTcpNoDelay(true);}
        @Override public InputStream getInputStream()throws IOException{return socket.getInputStream();}
        @Override public synchronized OutputStream getOutputStream()throws IOException{if(output==null)output=new FirstFlightStream(socket.getOutputStream());return output;}
        @Override public void connect(SocketAddress address)throws IOException{socket.connect(address);}
        @Override public void connect(SocketAddress address,int timeout)throws IOException{socket.connect(address,timeout);}
        @Override public void bind(SocketAddress address)throws IOException{socket.bind(address);}
        @Override public InetAddress getInetAddress(){return socket.getInetAddress();}
        @Override public InetAddress getLocalAddress(){return socket.getLocalAddress();}
        @Override public int getPort(){return socket.getPort();}
        @Override public int getLocalPort(){return socket.getLocalPort();}
        @Override public SocketAddress getRemoteSocketAddress(){return socket.getRemoteSocketAddress();}
        @Override public SocketAddress getLocalSocketAddress(){return socket.getLocalSocketAddress();}
        @Override public java.nio.channels.SocketChannel getChannel(){return socket.getChannel();}
        @Override public void setSoTimeout(int timeout)throws SocketException{socket.setSoTimeout(timeout);}
        @Override public int getSoTimeout()throws SocketException{return socket.getSoTimeout();}
        @Override public void setTcpNoDelay(boolean value)throws SocketException{socket.setTcpNoDelay(value);}
        @Override public boolean getTcpNoDelay()throws SocketException{return socket.getTcpNoDelay();}
        @Override public void setSoLinger(boolean value,int timeout)throws SocketException{socket.setSoLinger(value,timeout);}
        @Override public int getSoLinger()throws SocketException{return socket.getSoLinger();}
        @Override public void setSendBufferSize(int size)throws SocketException{socket.setSendBufferSize(size);}
        @Override public int getSendBufferSize()throws SocketException{return socket.getSendBufferSize();}
        @Override public void setReceiveBufferSize(int size)throws SocketException{socket.setReceiveBufferSize(size);}
        @Override public int getReceiveBufferSize()throws SocketException{return socket.getReceiveBufferSize();}
        @Override public void setKeepAlive(boolean value)throws SocketException{socket.setKeepAlive(value);}
        @Override public boolean getKeepAlive()throws SocketException{return socket.getKeepAlive();}
        @Override public void setReuseAddress(boolean value)throws SocketException{socket.setReuseAddress(value);}
        @Override public boolean getReuseAddress()throws SocketException{return socket.getReuseAddress();}
        @Override public void setOOBInline(boolean value)throws SocketException{socket.setOOBInline(value);}
        @Override public boolean getOOBInline()throws SocketException{return socket.getOOBInline();}
        @Override public void setTrafficClass(int value)throws SocketException{socket.setTrafficClass(value);}
        @Override public int getTrafficClass()throws SocketException{return socket.getTrafficClass();}
        @Override public void sendUrgentData(int value)throws IOException{socket.sendUrgentData(value);}
        @Override public void setPerformancePreferences(int connection,int latency,int bandwidth){socket.setPerformancePreferences(connection,latency,bandwidth);}
        @Override public void shutdownInput()throws IOException{socket.shutdownInput();}
        @Override public void shutdownOutput()throws IOException{socket.shutdownOutput();}
        @Override public boolean isConnected(){return socket.isConnected();}
        @Override public boolean isBound(){return socket.isBound();}
        @Override public boolean isClosed(){return socket.isClosed();}
        @Override public boolean isInputShutdown(){return socket.isInputShutdown();}
        @Override public boolean isOutputShutdown(){return socket.isOutputShutdown();}
        @Override public synchronized void close()throws IOException{socket.close();}
    }
}
