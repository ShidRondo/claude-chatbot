require("dotenv").config();
const express = require("express");
const cors = require("cors");
const { Anthropic } = require("@anthropic-ai/sdk");
const admin = require("firebase-admin");

const app = express();
app.use(cors());
app.use(express.json());

// Initialize Firebase Admin
const serviceAccount = require("./firebase-service-account.json");

admin.initializeApp({
  credential: admin.credential.cert(serviceAccount),
});

const db = admin.firestore();

// Initialize Anthropic
const anthropic = new Anthropic({
  apiKey: process.env.ANTHROPIC_API_KEY,
});

const ANTHROPIC_MODEL = process.env.ANTHROPIC_MODEL || "claude-sonnet-4-6";

// Health check
app.get("/", (req, res) => {
  res.send("API is running.");
});

// Browser test page for the chat endpoint
app.get("/chat", (req, res) => {
  res.type("html").send(`
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Chat Test</title>
    <style>
      body {
        font-family: Arial, sans-serif;
        margin: 2rem;
        max-width: 720px;
      }

      textarea,
      input,
      button {
        box-sizing: border-box;
        display: block;
        font: inherit;
        margin-top: 0.5rem;
        width: 100%;
      }

      textarea {
        min-height: 120px;
        resize: vertical;
      }

      button {
        cursor: pointer;
        margin-top: 1rem;
        padding: 0.75rem;
      }

      pre {
        background: #f4f4f4;
        overflow: auto;
        padding: 1rem;
        white-space: pre-wrap;
      }
    </style>
  </head>
  <body>
    <h1>Chat Test</h1>
    <form id="chat-form">
      <label>
        User ID
        <input id="user-id" value="browser-test">
      </label>
      <label>
        Message
        <textarea id="message" required>Hello</textarea>
      </label>
      <button type="submit">Send</button>
    </form>
    <h2>Response</h2>
    <pre id="response">Waiting...</pre>

    <script>
      const form = document.getElementById("chat-form");
      const output = document.getElementById("response");

      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        output.textContent = "Sending...";

        try {
          const response = await fetch("/chat", {
            method: "POST",
            headers: {
              "Content-Type": "application/json"
            },
            body: JSON.stringify({
              userId: document.getElementById("user-id").value,
              message: document.getElementById("message").value
            })
          });

          const data = await response.json();
          output.textContent = JSON.stringify(data, null, 2);
        } catch (error) {
          output.textContent = error.message;
        }
      });
    </script>
  </body>
</html>
`);
});

// Normal chat endpoint
app.post("/chat", async (req, res) => {
  try {
    const { userId, message } = req.body;

    if (!message) {
      return res.status(400).json({ error: "Message is required." });
    }

    const response = await anthropic.messages.create({
      model: ANTHROPIC_MODEL,
      max_tokens: 500,
      messages: [
        {
          role: "user",
          content: message,
        },
      ],
    });

    const reply = response.content[0].text;

    // Save to Firestore
    await db.collection("chats").add({
      userId: userId || "anonymous",
      message,
      reply,
      timestamp: new Date().toISOString(),
    });

    res.json({ reply });
  } catch (error) {
    console.error("Error in /chat:", error);
    res.status(500).json({ error: error.message });
  }
});

// Document Q&A endpoint
app.post("/doc-chat", async (req, res) => {
  try {
    const { userId, docId, question } = req.body;

    if (!docId || !question) {
      return res.status(400).json({ error: "docId and question are required." });
    }

    const docRef = await db.collection("docs").doc(docId).get();

    if (!docRef.exists) {
      return res.status(404).json({ error: "Document not found." });
    }

    const docData = docRef.data();
    const documentText = docData.content || "";

    const prompt = `
You are answering based only on the document below.

DOCUMENT:
${documentText}

QUESTION:
${question}

Answer clearly and only based on the document.
`;

    const response = await anthropic.messages.create({
      model: ANTHROPIC_MODEL,
      max_tokens: 500,
      messages: [
        {
          role: "user",
          content: prompt,
        },
      ],
    });

    const reply = response.content[0].text;

    // Save Q&A log
    await db.collection("chats").add({
      userId: userId || "anonymous",
      docId,
      question,
      reply,
      mode: "document_qa",
      timestamp: new Date().toISOString(),
    });

    res.json({ reply });
  } catch (error) {
    console.error("Error in /doc-chat:", error);
    res.status(500).json({ error: error.message });
  }
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`Server running on port ${PORT}`);
});
