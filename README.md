<div align="center">

# 🤖 AWS Serverless AI Chat

**A secure, full-stack, serverless chatbot on AWS: Cognito sign-in, private per-user history, and export to TXT and PDF.**

![AWS Lambda](https://img.shields.io/badge/AWS_Lambda-FF9900?style=for-the-badge&logo=awslambda&logoColor=white)
![API Gateway](https://img.shields.io/badge/API_Gateway-FF4F8B?style=for-the-badge&logo=amazonapigateway&logoColor=white)
![Cognito](https://img.shields.io/badge/Amazon_Cognito-DD344C?style=for-the-badge&logo=amazoncognito&logoColor=white)
![DynamoDB](https://img.shields.io/badge/DynamoDB-4053D6?style=for-the-badge&logo=amazondynamodb&logoColor=white)
![Amazon S3](https://img.shields.io/badge/Amazon_S3-569A31?style=for-the-badge&logo=amazons3&logoColor=white)
![AWS Amplify](https://img.shields.io/badge/AWS_Amplify-FF9900?style=for-the-badge&logo=awsamplify&logoColor=white)
![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI_API-412991?style=for-the-badge&logo=openai&logoColor=white)

</div>

---

## 📖 About

**Academic Chat** is a web chatbot that runs entirely on **serverless AWS services**.

Users **sign in with Amazon Cognito**. Each user's conversation is stored privately in **DynamoDB**, so it follows them to any device and nobody else can see it. After sign-in the history loads automatically, and the user's name is shown at the top of the chat. Users can also **download their full history** as a TXT or PDF file, kept in **Amazon S3**.

The AI replies come from the **OpenAI Responses API**.

> Built as part of the **AWS Academy Cloud Developing** course: *Lab: Building a Full-Stack Serverless Chat Application* (Tasks 1–15).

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
| 🔐 | **Sign-in with Amazon Cognito** | Hosted login page, Authorization Code flow with **PKCE**; self sign-up is disabled |
| 🧠 | **Conversation memory** | Full history saved in DynamoDB; only the **last 6 messages** + the new prompt are sent to OpenAI |
| 📜 | **History loads after sign-in** | `GET /history` returns the signed-in user's conversation on any device |
| 👤 | **Signed-in user's name** | Shown at the top of the chat, taken from the Cognito token |
| 🔒 | **Private per-user data** | The user is identified **only** by the verified token, never by data sent from the browser |
| 📄 | **Export to TXT / PDF** | One-click download; the PDF supports Hebrew and Arabic (right-to-left) |
| 🗂️ | **Files kept in S3** | Private bucket; downloads use **presigned URLs** valid for 5 minutes |
| 🚦 | **Abuse protection** | API throttling, a daily message quota per user, and a prompt length limit |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U([👤 Browser]) --> A[AWS Amplify<br/>index.html · app.js]
    U <-- "sign in (PKCE)" --> C[Amazon Cognito<br/>User Pool]
    A -- "POST /chat<br/>GET /history<br/>POST /export<br/>+ ID token" --> G[Amazon API Gateway<br/>Cognito authorizer · throttling]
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
| **AWS Amplify** | Hosts the static frontend over HTTPS |
| **Amazon Cognito** | User pool and hosted sign-in page; issues signed ID tokens |
| **Amazon API Gateway** | REST API with a **Cognito authorizer** on every route, CORS and throttling |
| **AWS Lambda** | `chat_openai` (chat + history) · `chat_export` (TXT/PDF files) |
| **Lambda Layers** | `openai`, and `fpdf2` + fonts for PDFs (Python 3.12) |
| **Amazon DynamoDB** | Messages keyed by `user_id` (the Cognito `sub`) and `ts`; also stores daily quotas |
| **Amazon S3** | Keeps every exported file in a private bucket |
| **OpenAI Responses API** | Generates the AI replies |

---

## ⚙️ How It Works

**Signing in**
1. The user clicks **Sign in** and is redirected to the Cognito hosted page (Authorization Code + PKCE).
2. Cognito returns a code; the page exchanges it for an **ID token**.
3. The page calls `GET /history` and shows the user's name and saved conversation.

**Sending a message (`POST /chat`)**
1. The page sends `{ user_prompt }` with the ID token in the `Authorization` header.
2. API Gateway's **Cognito authorizer** verifies the token; invalid or missing tokens get `401`.
3. `chat_openai` takes the user from the token (`sub`), checks the prompt length and the daily quota.
4. It loads the user's last 6 messages, calls OpenAI (`store=False`), saves both messages, and returns the reply.

**Downloading the history (`POST /export`)**
1. The page sends `{ format }` (`txt` or `pdf`) with the token.
2. `chat_export` builds the file from the user's full history, saves it under `exports/<sub>/` in S3, and returns a 5-minute presigned URL.

---

## 📂 Repository Structure

```
.
├── frontend/
│   ├── index.html                 # Page structure + Content-Security-Policy
│   ├── style.css                  # Styles
│   └── app.js                     # Cognito sign-in (PKCE), chat, history, downloads
├── lambda/
│   ├── chat_openai/
│   │   └── lambda_function.py     # POST /chat and GET /history
│   └── chat_export/
│       └── lambda_function.py     # POST /export (TXT / PDF in S3)
├── layers/
│   ├── build_layers.sh            # Builds openai-layer.zip and pdf-layer.zip
│   ├── openai-requirements.txt
│   └── pdf-requirements.txt
├── notebook/
│   └── openai_chat.py             # Task 1: a simple Python chat loop (Google Colab)
├── scripts/
│   └── check.sh                   # Verifies the deployment and runs basic attack tests
├── .gitignore
└── README.md
```

---

## 🔌 API Reference

Every request must include the Cognito **ID token**:

```
Authorization: <id_token>
```

### `POST /chat`
```json
// Request
{ "user_prompt": "What is AWS Lambda?" }

// Response 200
{ "response": "AWS Lambda is a serverless compute service..." }
```

### `GET /history`
```json
// Response 200
{
  "user_name": "Hadeel",
  "messages": [
    { "role": "user", "content": "What is AWS Lambda?" },
    { "role": "assistant", "content": "AWS Lambda is..." }
  ]
}
```

### `POST /export`
```json
// Request
{ "format": "pdf" }

// Response 200
{ "download_url": "https://<bucket>.s3.amazonaws.com/exports/<sub>/...pdf?X-Amz-Signature=...", "format": "pdf", "messages": 12 }
```

| Status | Meaning |
|---|---|
| `200` | Success |
| `400` | Invalid input (empty or too-long prompt, bad `format`, invalid JSON) |
| `401` | Missing, expired or invalid token |
| `404` | No history to export |
| `429` | Daily message limit reached, or too many requests |
| `502` | The AI service did not respond |

---

## 🚀 Deployment Guide

All steps use region **`us-east-1`**.

<details>
<summary><b>1. Build the Lambda layers</b></summary>

```bash
cd layers && chmod +x build_layers.sh && ./build_layers.sh
```
In **Lambda → Layers → Create layer**, upload `openai-layer.zip` and `pdf-layer.zip` (Python 3.12, x86_64).
</details>

<details>
<summary><b>2. DynamoDB and S3</b></summary>

- Table `chat-history`: partition key `user_id` (String), sort key `ts` (Number)
- A private S3 bucket for exports (keep **Block all public access** on)
</details>

<details>
<summary><b>3. Amazon Cognito</b></summary>

1. Create a user pool with an app client of type **Single-page application** (public, no secret).
2. Sign-in identifier: **email**; disable **self-registration**; add the `name` attribute.
3. App client → **Login pages**: callback and sign-out URL = your Amplify URL (with a trailing `/`),
   grant type **Authorization code**, scopes `openid email profile`.
4. Create users (`admin-create-user`) and set their `name`.
</details>

<details>
<summary><b>4. Lambda functions</b></summary>

| | `chat_openai` | `chat_export` |
|---|---|---|
| Code | `lambda/chat_openai/lambda_function.py` | `lambda/chat_export/lambda_function.py` |
| Layer | openai layer | pdf layer |
| Memory / Timeout | 256 MB / 30 s | 256 MB / 30 s |
| Env variables | `OPENAI_API_KEY`, `OPENAI_MODEL` (e.g. `gpt-4.1-mini`), `TABLE_NAME`, `ALLOWED_ORIGIN` | `BUCKET_NAME`, `TABLE_NAME`, `ALLOWED_ORIGIN` |

`ALLOWED_ORIGIN` is your Amplify URL **without** a trailing slash.
Optional: `DAILY_MESSAGE_LIMIT` (default 50).
</details>

<details>
<summary><b>5. API Gateway</b></summary>

1. Create a REST API with `POST /chat`, `GET /history` (→ `chat_openai`) and `POST /export` (→ `chat_export`), all with **Lambda proxy integration**.
2. Create a **Cognito authorizer** (token source `Authorization`) and attach it to all three methods (not to `OPTIONS`).
3. **Enable CORS** on each resource with your Amplify origin, including the **Default 4XX / 5XX** gateway responses.
4. **Deploy** to stage `prod` and set stage **throttling** (e.g. 5 requests/second, burst 10).
</details>

<details>
<summary><b>6. Frontend</b></summary>

1. In `frontend/app.js`, fill in `apiBase`, `cognitoDomain` and `clientId`.
2. In `frontend/index.html`, put the same API and Cognito domains in the `connect-src` part of the Content-Security-Policy.
3. Zip `index.html`, `style.css` and `app.js` and deploy with **AWS Amplify** (Deploy without Git, or `aws amplify create-deployment` / `start-deployment`).
</details>

<details>
<summary><b>7. Verify</b></summary>

Fill in the IDs at the top of `scripts/check.sh` and run it in AWS CloudShell:
```bash
bash scripts/check.sh
```
</details>

---

## 🔐 Security

| Threat | Protection |
|---|---|
| Using the API without signing in | **Cognito authorizer** on every route; missing or forged tokens get `401` before Lambda runs |
| Reading another user's history (IDOR) | The user is taken **only** from the verified token (`sub`); `user_id` sent by the browser is ignored |
| Creating accounts to abuse the chat | **Self sign-up is disabled**; only the administrator creates users |
| Flooding / cost abuse | API Gateway **throttling**, a **daily quota** per user, a **2,000-character** prompt limit and a cap on reply length |
| Prompt injection | System instructions; the model never has access to keys, other users or configuration, so there is nothing to leak |
| XSS | Messages are rendered with `textContent`; a strict **Content-Security-Policy** allows only the site's own scripts |
| Other websites calling the API | CORS allows **only** the Amplify origin |
| Leaking files | Private S3 bucket; presigned links expire after **5 minutes** |
| Leaking details through errors or logs | Generic error messages; requests and tokens are **not** logged |
| Leaking the OpenAI key | Stored only as a Lambda environment variable; never in the frontend or the repository (use **Secrets Manager** in production) |

The real IDs in `frontend/` and `scripts/check.sh` are replaced with `YOUR_...` placeholders in this repository.

---

## 🎓 What I Learned

- Building **serverless, event-driven** applications with Lambda, API Gateway and DynamoDB
- Adding **authentication** with Amazon Cognito (hosted UI, Authorization Code + PKCE, ID tokens)
- Protecting a REST API with a **Cognito authorizer** and preventing **IDOR** by trusting only token claims
- Packaging Python libraries as **Lambda Layers** for the right runtime
- **Lambda proxy** integrations and **CORS** (preflight, gateway responses)
- Designing a DynamoDB key schema for "latest N messages" and per-user quotas
- Managing **LLM conversation state** manually to control token usage and cost
- Sharing private S3 files safely with **presigned URLs**
- Deploying to **AWS Amplify** with the AWS CLI

---

<div align="center">

Made by **Hadeel Mhameed** · AWS Academy Cloud Developing

</div>
