package com.applicationtracker.workspace;

import org.junit.Test;
import java.util.Arrays;
import static org.junit.Assert.*;

public class WorkspaceFilePickerTest {
    @Test public void resumePickerSupportsAllAcceptedFormatsAndProviderMimeVariants() {
        String[] types = WorkspaceFilePicker.mimeTypes(new String[]{".pdf,.docx,.txt,.md"});
        for (String type : new String[]{"application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "text/plain", "text/markdown", "text/x-markdown", "application/octet-stream"}) {
            assertTrue(type, Arrays.asList(types).contains(type));
        }
    }

    @Test public void letterPickerRemainsLimitedToPdfAndText() {
        assertArrayEquals(new String[]{"application/pdf", "text/plain"}, WorkspaceFilePicker.mimeTypes(new String[]{" .PDF", ".txt", "text/plain"}));
    }

    @Test public void emptyOrWildcardAcceptLetsTheSystemShowAllDocuments() {
        assertEquals(0, WorkspaceFilePicker.mimeTypes(null).length);
        assertEquals(0, WorkspaceFilePicker.mimeTypes(new String[]{""}).length);
        assertEquals(0, WorkspaceFilePicker.mimeTypes(new String[]{"application/pdf", "*/*"}).length);
        assertEquals(0, WorkspaceFilePicker.mimeTypes(new String[]{"invalid", "file:///private/path"}).length);
    }
}
