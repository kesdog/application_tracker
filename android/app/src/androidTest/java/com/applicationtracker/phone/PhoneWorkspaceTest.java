package com.applicationtracker.phone;

import android.webkit.WebView;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.test.ext.junit.rules.ActivityScenarioRule;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.Rule;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/** Real APK/WebView storage coverage; Google and a desktop host are never used. */
@RunWith(AndroidJUnit4.class)
public class PhoneWorkspaceTest {
    @Rule public ActivityScenarioRule<MainActivity> activity = new ActivityScenarioRule<>(MainActivity.class);
    private String evaluate(String source) throws Exception {
        CountDownLatch done = new CountDownLatch(1); AtomicReference<String> result = new AtomicReference<>();
        activity.getScenario().onActivity(host -> {
            WebView web = (WebView) ((android.view.ViewGroup) host.findViewById(android.R.id.content)).getChildAt(0);
            web.evaluateJavascript(source, value -> { result.set(value); done.countDown(); });
        });
        assertTrue("WebView evaluation timed out", done.await(10, TimeUnit.SECONDS)); return result.get();
    }
    private void waitFor(String condition) throws Exception {
        for (int attempt = 0; attempt < 120; attempt++) { if ("true".equals(evaluate(condition))) return; Thread.sleep(250); }
        fail("Phone UI did not reach expected state: " + condition);
    }
    private void click(String label) throws Exception {
        evaluate("Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === '" + label + "').click()");
    }
    private void passphrase() throws Exception {
        evaluate("document.querySelectorAll('input[type=password]').forEach(i => {i.value='synthetic offline phrase 2026';i.dispatchEvent(new Event('input',{bubbles:true}))})");
    }
    private void rotate(int orientation, int expected) throws Exception {
        activity.getScenario().onActivity(host -> host.setRequestedOrientation(orientation));
        for (int attempt = 0; attempt < 100; attempt++) {
            AtomicReference<Boolean> ready = new AtomicReference<>(false);
            activity.getScenario().onActivity(host -> ready.set(host.getResources().getConfiguration().orientation == expected));
            if (ready.get()) return;
            Thread.sleep(100);
        }
        fail("Orientation did not change");
    }
    private void assertSafeViewport() {
        activity.getScenario().onActivity(host -> {
            android.view.ViewGroup content = host.findViewById(android.R.id.content);
            WebView web = (WebView) content.getChildAt(0);
            WindowInsetsCompat insets = ViewCompat.getRootWindowInsets(content);
            assertNotNull(insets);
            Insets safe = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            int[] position = new int[2]; web.getLocationInWindow(position);
            assertTrue("WebView overlaps top system UI", position[1] >= safe.top);
            assertTrue("WebView overlaps left system UI", position[0] >= safe.left);
            assertTrue("WebView overlaps right system UI", position[0] + web.getWidth() <= host.getWindow().getDecorView().getWidth() - safe.right);
            assertTrue("WebView overlaps bottom system UI", position[1] + web.getHeight() <= host.getWindow().getDecorView().getHeight() - safe.bottom);
        });
    }
    @Test public void localWorkspaceSurvivesActivityRecreationWithoutAProvider() throws Exception {
        waitFor("!!document.querySelector('h1') && document.querySelector('h1').textContent.includes('Your phone workspace')");
        click("Create local workspace"); passphrase(); click("Create workspace");
        waitFor("document.body.textContent.includes('On this device')"); click("Add record");
        evaluate("for (const [label,value] of [['Company','Synthetic Android employer'],['Job title','Engineer'],['Email reference','Synthetic local source']]) { const l=Array.from(document.querySelectorAll('label')).find(l=>l.firstChild.textContent.trim()===label); const i=l.querySelector('input');i.value=value;i.dispatchEvent(new Event('input',{bubbles:true})); }");
        evaluate("window.rotationDocument = 'original'");
        rotate(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE, Configuration.ORIENTATION_LANDSCAPE);
        waitFor("innerWidth > innerHeight");
        assertEquals("\"original\"", evaluate("window.rotationDocument"));
        assertEquals("true", evaluate("Array.from(document.querySelectorAll('input')).some(i => i.value === 'Synthetic Android employer')"));
        assertSafeViewport();
        rotate(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT, Configuration.ORIENTATION_PORTRAIT);
        waitFor("innerHeight > innerWidth");
        assertEquals("\"original\"", evaluate("window.rotationDocument"));
        assertEquals("true", evaluate("Array.from(document.querySelectorAll('input')).some(i => i.value === 'Synthetic Android employer')"));
        assertSafeViewport();
        click("Save on this phone"); waitFor("document.body.textContent.includes('Synthetic Android employer')");
        waitFor("!!document.querySelector('textarea[aria-label=\"Motivation letter\"]')");
        evaluate("const letter=document.querySelector('textarea[aria-label=\"Motivation letter\"]');letter.value='Synthetic private Android letter';letter.dispatchEvent(new Event('input',{bubbles:true}));");
        click("Attach as TXT"); waitFor("document.body.textContent.includes('motivation-letter.txt')");
        activity.getScenario().recreate(); waitFor("document.body.textContent.includes('Unlock offline')"); passphrase(); click("Unlock this phone");
        waitFor("document.body.textContent.includes('Synthetic Android employer')");
        waitFor("document.body.textContent.includes('motivation-letter.txt')");
        assertEquals("true", evaluate("!document.body.textContent.includes('Connect Google for sync')"));
    }
}
