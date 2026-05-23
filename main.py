from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv
import os
import datetime

import firebase_admin
from firebase_admin import credentials, firestore

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage

load_dotenv()

# Firebase init
firebase_service_account = os.getenv(
    "FIREBASE_SERVICE_ACCOUNT",
    "firebase-service-account.json",
)
cred = credentials.Certificate(firebase_service_account)
if not firebase_admin._apps:
    firebase_admin.initialize_app(cred)

db = firestore.client()

# Claude / LangChain
llm = ChatAnthropic(
    model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
    anthropic_api_key=os.getenv("ANTHROPIC_API_KEY")
)

app = FastAPI(
    title="Claude Chatbot API",
    description="FastAPI backend for chat and document Q&A.",
    version="1.0.0",
)

@app.get("/")
def root():
    return {"message": "API is running"}

@app.get("/chat", response_class=HTMLResponse, include_in_schema=False)
def chat_page():
    return """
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

      input,
      textarea,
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
              user_id: document.getElementById("user-id").value,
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
"""

class ChatReq(BaseModel):
    user_id: str = Field(
        examples=["browser-test"],
        description="ID for the user sending the message.",
    )
    message: str = Field(
        examples=["Hello, can you help me test this chatbot?"],
        description="Message to send to Claude.",
    )

@app.post(
    "/chat",
    summary="Chat with Claude",
    description="Send one message to Claude and save the exchange in Firestore.",
)
def chat(req: ChatReq):
    msgs = [
        SystemMessage(content="You are a helpful assistant. Keep responses clear and concise."),
        HumanMessage(content=req.message),
    ]

    res = llm.invoke(msgs).content

    db.collection("chats").add({
        "user_id": req.user_id,
        "user_message": req.message,
        "assistant_message": res,
        "mode": "chat",
        "ts": datetime.datetime.utcnow(),
    })

    return {"reply": res}

class DocQAReq(BaseModel):
    user_id: str = Field(
        examples=["browser-test"],
        description="ID for the user asking the question.",
    )
    doc_id: str = Field(
        examples=["my-document-id"],
        description="Firestore document ID from the docs collection.",
    )
    question: str = Field(
        examples=["What is this document about?"],
        description="Question to answer from the document content.",
    )

@app.post(
    "/docqa",
    summary="Ask About A Document",
    description="Answer a question using a document stored in Firestore.",
)
def docqa(req: DocQAReq):
    doc_ref = db.collection("docs").document(req.doc_id).get()

    if not doc_ref.exists:
        return {"reply": "Document not found."}

    # Use the same field name your Firestore document actually has
    doc_data = doc_ref.to_dict()
    doc_text = doc_data.get("text") or doc_data.get("content") or ""

    prompt = f"""
Answer ONLY using the context below.
If the answer is not in the context, say: "I don't know based on this document."

Context:
{doc_text}

Question:
{req.question}
"""

    res = llm.invoke([HumanMessage(content=prompt)]).content

    db.collection("chats").add({
        "user_id": req.user_id,
        "mode": "docqa",
        "doc_id": req.doc_id,
        "question": req.question,
        "assistant_message": res,
        "ts": datetime.datetime.utcnow(),
    })

    return {"reply": res}
