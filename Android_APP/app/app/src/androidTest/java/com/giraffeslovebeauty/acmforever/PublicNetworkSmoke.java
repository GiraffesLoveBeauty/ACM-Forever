package com.giraffeslovebeauty.acmforever;

import android.app.Activity;
import android.app.Instrumentation;
import android.os.Bundle;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import javax.net.ssl.HttpsURLConnection;

/** Opt-in disposable-device test: anonymous reads only; no login or real user data. */
final class PublicNetworkSmoke {
    static void run(Instrumentation instrumentation) {
        Bundle result=new Bundle();StringBuilder evidence=new StringBuilder();boolean passed=false;
        try {
            String origin="https://acm.cjluacmpanle.top";
            evidence.append("TLS_PROVIDER ").append(HttpsURLConnection.getDefaultSSLSocketFactory().getClass().getName()).append('\n');
            evidence.append("ROUTE ").append(ProxySelector.getDefault().select(URI.create(origin))).append('\n');
            try {
                HttpsURLConnection baseline=(HttpsURLConnection)new URL(origin+"/health").openConnection();
                baseline.setConnectTimeout(5000);baseline.setReadTimeout(10000);baseline.setInstanceFollowRedirects(false);
                try{evidence.append("BASELINE HTTP ").append(baseline.getResponseCode()).append('\n');}
                finally{baseline.disconnect();}
            }catch(Exception failure){evidence.append("BASELINE ").append(failure.getClass().getSimpleName()).append(": ").append(failure.getMessage()).append('\n');}
            for(String path:new String[]{"/health","/api/auth/me","/api/mobile/v1/capabilities"}) {
                HttpURLConnection connection=BusinessConnections.open(new URL(origin+path));
                connection.setConnectTimeout(5000);connection.setReadTimeout(10000);connection.setInstanceFollowRedirects(false);
                try {
                    int status=connection.getResponseCode();
                    if(status!=200)throw new AssertionError(path+" HTTP "+status);
                    ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                    try(InputStream input=connection.getInputStream()){byte[] buffer=new byte[1024];int n;while((n=input.read(buffer))!=-1){if(bytes.size()+n>32768)throw new IOException("Diagnostic response too large");bytes.write(buffer,0,n);}}
                    JSONObject value=new JSONObject(bytes.toString("UTF-8"));
                    if(path.equals("/health")&&!value.optString("status").equals("ok"))throw new AssertionError("Health mismatch");
                    if(path.equals("/api/auth/me")&&value.optBoolean("authenticated"))throw new AssertionError("Probe must be anonymous");
                    evidence.append("COMPAT ").append(path).append(" HTTP 200 ").append(((HttpsURLConnection)connection).getCipherSuite()).append('\n');
                }finally{connection.disconnect();}
            }
            // Exercise the same origin and transport through the actual application API client.
            ApiClient api=new ApiClient();api.setBaseUrl(origin);api.setNetworkAvailable(()->true);
            JSONObject session=api.getObject("/api/auth/me");
            if(session.optBoolean("authenticated")||api.isLoggedIn())throw new AssertionError("Anonymous state changed");
            evidence.append("API_CLIENT anonymous session HTTP 200; no account sent\n");
            passed=true;
        }catch(Throwable failure){evidence.append(failure.getClass().getName()).append(": ").append(failure.getMessage()).append('\n').append(android.util.Log.getStackTraceString(failure));}
        result.putString("stream",evidence.toString());result.putBoolean("passed",passed);
        instrumentation.finish(passed?Activity.RESULT_OK:Activity.RESULT_CANCELED,result);
    }
}
