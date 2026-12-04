package org.stronghold.port;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public final class UpdateCheckSelfcheck {
    public static void main(String[] args) throws Exception {
        UpdateCheck current = UpdateCheck.parse("versionCode=34\nversionName=1.2-release\n");
        assert current.versionCode == 34 && current.versionName.equals("1.2-release");
        assert UpdateCheck.parse("versionCode=35\nversionName=1.3-release").versionCode > current.versionCode;
        for (String invalid : new String[]{"", "versionCode=35", "versionCode=-1\nversionName=x",
                "versionCode=2147483648\nversionName=x", "versionCode=3.5\nversionName=x",
                "versionCode=35\nversionName=bad\\nname", "versionCode=35\nversionName=\\uZZZZ"}) {
            try { UpdateCheck.parse(invalid); throw new AssertionError(invalid); }
            catch (IOException expected) { }
        }
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", request -> {
            String path = request.getRequestURI().getPath();
            byte[] body = (path.equals("/large") ? new String(new char[8193]).replace('\0', 'x')
                    : "versionCode=35\nversionName=1.3-release").getBytes(StandardCharsets.UTF_8);
            request.sendResponseHeaders(path.equals("/missing") ? 404 : path.equals("/error") ? 500 : 200, body.length);
            try { request.getResponseBody().write(body); } finally { request.close(); }
        });
        server.start();
        try {
            String base = "http://127.0.0.1:" + server.getAddress().getPort();
            assert UpdateCheck.fetch(new URL(base + "/ok")).versionCode == 35;
            assert UpdateCheck.fetch(new URL(base + "/missing")) == null;
            for (String path : new String[]{"/error", "/large"}) {
                try { UpdateCheck.fetch(new URL(base + path)); throw new AssertionError(path); }
                catch (IOException expected) { }
            }
        } finally { server.stop(0); }
        System.out.println("PASS update metadata validation, version comparison, HTTP success/404/error and size limit");
    }
}
