package org.stronghold.port;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.StringReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Properties;

/** Future releases attach UTF-8 update.properties with versionCode and versionName. */
final class UpdateCheck {
    static final String RELEASE = "https://github.com/phys-winner/pc_decomp_strhld/releases/latest";
    static final String MANIFEST = RELEASE + "/download/update.properties";
    final int versionCode;
    final String versionName;

    private UpdateCheck(int code, String name) { versionCode = code; versionName = name; }

    static UpdateCheck parse(String text) throws IOException {
        Properties values = new Properties();
        try {
            values.load(new StringReader(text));
            String code = values.getProperty("versionCode", "").trim();
            String name = values.getProperty("versionName", "").trim();
            if (!code.matches("[1-9][0-9]*") || name.isEmpty() || name.length() > 100
                    || name.chars().anyMatch(Character::isISOControl))
                throw new IllegalArgumentException("Invalid update metadata");
            return new UpdateCheck(Integer.parseInt(code), name);
        } catch (IllegalArgumentException invalid) {
            throw new IOException("Invalid update metadata", invalid);
        }
    }

    static UpdateCheck fetch(URL url) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) url.openConnection();
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(10000);
        connection.setRequestProperty("User-Agent", "Stronghold-Launcher");
        try {
            int status = connection.getResponseCode();
            if (status == 404) return null;
            if (status != 200) throw new IOException("HTTP " + status);
            try (InputStream input = connection.getInputStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                byte[] buffer = new byte[1024];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (data.size() + count > 8192) throw new IOException("Update metadata too large");
                    data.write(buffer, 0, count);
                }
                return parse(new String(data.toByteArray(), StandardCharsets.UTF_8));
            }
        } finally { connection.disconnect(); }
    }
}
