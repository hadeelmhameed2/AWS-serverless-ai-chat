<div align="center">

# 🤖 AWS Serverless AI Chat

**A full-stack, serverless chatbot on AWS, with per-user memory and chat-history export to TXT and PDF.**

![AWS Lambda](https://img.shields.io/badge/AWS_Lambda-FF9900?style=for-the-badge&logo=awslambda&logoColor=white)
![API Gateway](https://img.shields.io/badge/API_Gateway-FF4F8B?style=for-the-badge&logo=amazonapigateway&logoColor=white)
![DynamoDB](https://img.shields.io/badge/DynamoDB-4053D6?style=for-the-badge&logo=amazondynamodb&logoColor=white)
![Amazon S3](https://img.shields.io/badge/Amazon_S3-569A31?style=for-the-badge&logo=amazons3&logoColor=white)
![AWS Amplify](https://img.shields.io/badge/AWS_Amplify-FF9900?style=for-the-badge&logo=awsamplify&logoColor=white)
![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI_API-412991?style=for-the-badge&logo=openai&logoColor=white)

</div>

---

## 📖 About

**Academic Chat** is a web chatbot that runs entirely on **serverless AWS services**: there are no servers to manage, and you pay only when it is used.

The AI replies come from the **OpenAI Responses API**. The bot **remembers the recent conversation** for each user by storing messages in **DynamoDB**, and users can **download their full chat history** as a TXT or PDF file stored in **Amazon S3**.

> Built as part of the **AWS Academy Cloud Developing** course: *Lab: Building a Full-Stack Serverless Chat Application*.

---

## 📑 Table of Contents

- [Features](#-features)
- [Architecture](#-architecture)
- [How It Works](#-how-it-works)
- [Repository Structure](#-repository-structure)
- [API Reference](#-api-reference)
- [Deployment Guide](#-deployment-guide)
- [Security](#-security)
- [What I Learned](#-what-i-learned)

---

## ✨ Features

| | Feature | Details |
|---|---|---|
| 💬 | **Chat interface** | Clean chat UI; send with the button or the **Enter** key |
| 🧠 | **Conversation memory** | Full history saved in DynamoDB; only the **last 6 messages** + the new prompt are sent to OpenAI to keep token costs low |
| 👤 | **Independent users** | Each browser gets a persistent `user_id` (in `localStorage`), so every user has a separate history |
| 🔒 | **No OpenAI-side state** | Uses `store=False`; conversation state lives only in DynamoDB |
| 📄 | **Export to TXT / PDF** | One-click download of the full history; the PDF supports Hebrew and Arabic (right-to-left) |
| 🗂️ | **Files kept in S3** | Every export is saved in a private bucket and shared through a temporary **presigned URL** (valid 1 hour) |
| ✅ | **Input validation** | Clear `400` / `404` JSON errors for missing or invalid input |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U([👤 User's browser]) --> A[AWS Amplify<br/>index.html]
    A -- "POST /chat" --> G[Amazon API Gateway<br/>REST API + CORS]
    A -- "POST /export" --> G
    G -- Lambda proxy --> L1[λ chat_openai<br/>+ openai layer]
    G -- Lambda proxy --> L2[λ chat_export<br/>+ pdf layer]
    L1 <--> D[(DynamoDB<br/>chat-history)]
    L1 <--> O[OpenAI<br/>Responses API]
    L2 --> D
    L2 --> S[(Amazon S3<br/>exports)]
    S -. presigned URL .-> U
```

| Service | Role in the project |
|---|---|
| **AWS Amplify** | Hosts the static frontend (`frontend/index.html`) over HTTPS |
| **Amazon API Gateway** | REST API with `POST /chat` and `POST /export`, Lambda proxy integration and CORS |
| **AWS Lambda** | `chat_openai` answers prompts · `chat_export` builds TXT/PDF files |
| **Lambda Layers** | Package external libraries: `openai`, and `fpdf2` + fonts for PDFs (Python 3.12) |
| **Amazon DynamoDB** | Stores every message, keyed by `user_id` (partition) and `ts` (sort) |
| **Amazon S3** | Keeps every exported file in a private bucket |
| **OpenAI Responses API** | Generates the AI replies |

---

## ⚙️ How It Works

**Sending a message (`POST /chat`)**
1. The page sends `{ user_id, user_prompt }` to API Gateway.
2. `chat_openai` **queries DynamoDB** for the user's 6 most recent messages (newest first, then re-ordered).
3. It sends those 6 messages + the new prompt to OpenAI with `store=False`.
4. It **saves both** the prompt and the AI reply to DynamoDB, then returns the reply.

**Downloading the history (`POST /export`)**
1. The page sends `{ user_id, format }` (`txt` or `pdf`).
2. `chat_export` reads the user's **full** history from DynamoDB (with pagination).
3. It builds the file (`fpdf2` for PDF), saves it to S3 under `exports/<user_id>/`, and returns a **presigned URL**.
4. The browser downloads the file straight from S3.

---

## 📂 Repository Structure

```
.
├── frontend/
│   └── index.html                 # Chat page (HTML + CSS + vanilla JavaScript)
├── lambda/
│   ├── chat_openai/
│   │   └── lambda_function.py     # Chat: DynamoDB memory + OpenAI call
│   └── chat_export/
│       └── lambda_function.py     # Export history to TXT / PDF in S3
├── layers/
│   ├── build_layers.sh            # Builds openai-layer.zip and pdf-layer.zip
│   ├── openai-requirements.txt
│   └── pdf-requirements.txt
├── notebook/
│   └── openai_chat.py             # Step 1: a simple Python chat loop (Google Colab)
├── .gitignore
└── README.md
```

---

## 🔌 API Reference

### `POST /chat`

```json
// Request
{ "user_id": "user-1234", "user_prompt": "What is AWS Lambda?" }

// Response 200
{ "response": "AWS Lambda is a serverless compute service..." }
```

### `POST /export`

```json
// Request
{ "user_id": "user-1234", "format": "pdf" }

// Response 200
{
  "download_url": "https://<bucket>.s3.amazonaws.com/exports/user-1234/...pdf?X-Amz-Signature=...",
  "file_key": "exports/user-1234/chat-history-20261206-120000.pdf",
  "format": "pdf",
  "messages": 12
}
```

| Status | Meaning |
|---|---|
| `200` | Success |
| `400` | Missing or invalid input (e.g. empty `user_prompt`, bad `format`) |
| `404` | No chat history for this user (export only) |
| `502` | The AI service did not respond |

---

## 🚀 Deployment Guide

All steps use the AWS Console in region **`us-east-1`**.

<details>
<summary><b>1. Build the Lambda layers</b></summary>

Run on Linux, macOS, WSL or **AWS CloudShell**:

```bash
cd layers
chmod +x build_layers.sh
./build_layers.sh
```

Then, in **Lambda → Layers → Create layer**, upload `openai-layer.zip` and `pdf-layer.zip`
(runtime **Python 3.12**, architecture **x86_64**).
</details>

<details>
<summary><b>2. Create the DynamoDB table</b></summary>

| Setting | Value |
|---|---|
| Table name | `chat-history` |
| Partition key | `user_id` (String) |
| Sort key | `ts` (Number) |
</details>

<details>
<summary><b>3. Create the S3 bucket</b></summary>

Create a private bucket for exports (keep **Block all public access** on).
</details>

<details>
<summary><b>4. Create the Lambda functions</b></summary>

| | `chat_openai` | `chat_export` |
|---|---|---|
| Runtime | Python 3.12 | Python 3.12 |
| Code | `lambda/chat_openai/lambda_function.py` | `lambda/chat_export/lambda_function.py` |
| Layer | openai layer | pdf layer |
| Timeout / Memory | 30 s / 128 MB | 30 s / 256 MB |
| Env variables | `OPENAI_API_KEY`, `OPENAI_MODEL` (e.g. `gpt-4.1-mini`), `TABLE_NAME` | `BUCKET_NAME`, `TABLE_NAME` |

The execution role needs DynamoDB (`Query`, `PutItem`) and S3 (`PutObject`, `GetObject`) permissions.
</details>

<details>
<summary><b>5. Create the REST API</b></summary>

1. In **API Gateway**, create a **REST API**.
2. Add resources `/chat` and `/export`, each with a **POST** method using **Lambda proxy integration**.
3. **Enable CORS** on both resources.
4. **Deploy** to a stage (e.g. `prod`) and copy the **Invoke URL**.
</details>

<details>
<summary><b>6. Deploy the frontend</b></summary>

1. In `frontend/index.html`, set `API_BASE` to your Invoke URL:
   ```js
   const API_BASE = "https://abc123.execute-api.us-east-1.amazonaws.com/prod";
   ```
2. Zip `index.html` and deploy it with **AWS Amplify → Deploy without Git**,
   or with the CLI (`aws amplify create-deployment` and `aws amplify start-deployment`).
</details>

---

## 🔐 Security

- 🔑 The **OpenAI API key is never in the code or the frontend**; it is read from a Lambda environment variable. For production, use **AWS Secrets Manager**.
- 🌐 The API URL in `frontend/index.html` is a **placeholder**. A public endpoint lets anyone spend your OpenAI credits, so add **throttling**, an **API key** or **authentication** (e.g. Amazon Cognito) before sharing it.
- 🪣 The S3 bucket is **private**; files are reachable only through presigned URLs that expire after 1 hour.
- 🚫 `.gitignore` keeps secrets, layer zips and exported chat files out of the repository.

---

## 🎓 What I Learned

- Building **event-driven, serverless** applications with Lambda, API Gateway and DynamoDB
- Packaging external Python libraries as **Lambda Layers** built for the right runtime
- The difference between **Lambda proxy** and **non-proxy** integrations, and handling **CORS preflight** requests
- Designing a DynamoDB key schema (`user_id` + `ts`) for fast "latest N messages" queries
- Managing **LLM conversation state** manually to control token usage and cost
- Sharing private S3 files safely with **presigned URLs**
- Deploying a static site to **AWS Amplify**, including through the AWS CLI

---

<div align="center">

Made by **Hadeel Mhameed** · AWS Academy Cloud Developing

</div>
