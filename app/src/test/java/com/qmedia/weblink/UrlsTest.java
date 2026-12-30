package com.qmedia.weblink;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

public class UrlsTest {
    @Test
    public void addsHttps() {
        assertEquals("https://example.com", Urls.normalize(" example.com "));
        assertEquals("https://www.nhk.or.jp/news?a=1#b", Urls.normalize("www.nhk.or.jp/news?a=1#b"));
        assertEquals("https://192.168.1.5:8080/x", Urls.normalize("192.168.1.5:8080/x"));
        assertEquals("https://example.com?q=a@b", Urls.normalize("example.com?q=a@b"));
    }

    @Test
    public void keepsHttpAndPath() {
        assertEquals("http://nas:5000/Photos", Urls.normalize("HTTP://NAS:5000/Photos"));
        assertEquals("https://ja.wikipedia.org/wiki/日本", Urls.normalize("https://ja.wikipedia.org/wiki/日本"));
    }

    @Test
    public void rejectsOtherText() {
        for (String bad : new String[] {"", "hello", "two words.com", "javascript:alert(1.2)", "ftp://example.com",
                "me@example.com", "https://", "example..com", ".com", "file:///sdcard/a.html"}) {
            assertNull(bad, Urls.normalize(bad));
        }
    }

    @Test
    public void shortensToHost() {
        assertEquals("youtube.com", Urls.host("https://www.youtube.com/watch?v=1"));
        assertEquals("nas:5000", Urls.host("http://nas:5000"));
    }

    @Test
    public void guessesName() {
        assertEquals("Nhk", Urls.guessName("https://www.nhk.or.jp/news"));
        assertEquals("Bbc", Urls.guessName("bbc.co.uk"));
        assertEquals("Wikipedia", Urls.guessName("ja.wikipedia.org"));
        assertEquals("Nas", Urls.guessName("http://nas:5000"));
        assertEquals("192.168.1.5", Urls.guessName("192.168.1.5:8080"));
        // Half-typed addresses
        for (String part : new String[] {"", "https://", "www.", ".", "..", "/", "a..b"}) Urls.guessName(part);
        assertEquals("", Urls.guessName("https://"));
    }
}
