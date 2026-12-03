package com.applicationtracker.phone;

import android.webkit.WebView;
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
    @Test public void localWorkspaceSurvivesActivityRecreationWithoutAProvider() throws Exception {
        waitFor("!!document.querySelector('h1') && document.querySelector('h1').textContent.includes('Your phone workspace')");
        click("Create local workspace"); passphrase(); click("Create workspace");
        waitFor("document.body.textContent.includes('On this device')"); click("Add record");
        evaluate("for (const [label,value] of [['Company','Synthetic Android employer'],['Job title','Engineer'],['Email reference','Synthetic local source']]) { const l=Array.from(document.querySelectorAll('label')).find(l=>l.firstChild.textContent.trim()===label); const i=l.querySelector('input');i.value=value;i.dispatchEvent(new Event('input',{bubbles:true})); }");
        click("Save on this phone"); waitFor("document.body.textContent.includes('Synthetic Android employer')");
        activity.getScenario().recreate(); waitFor("document.body.textContent.includes('Unlock offline')"); passphrase(); click("Unlock this phone");
        waitFor("document.body.textContent.includes('Synthetic Android employer')");
        assertEquals("true", evaluate("!document.body.textContent.includes('Connect Google for sync')"));
    }
}
