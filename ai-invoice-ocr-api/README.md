# 🧾 AI Invoice OCR API (FastAPI Backend)

A high-performance, asynchronous REST API built with **FastAPI** that uses **Multimodal Vision AI** (Google Gemini 1.5) to instantly extract structured financial data from raw images of receipts and invoices.

## Business Value 💼
Accounting firms and e-commerce platforms spend millions annually on manual data entry for receipts and invoices. Traditional OCR (Optical Character Recognition) systems are brittle and fail on crumpled receipts or weird fonts.

This **AI Invoice OCR API** solves that by:
- **True Understanding:** Using Multimodal AI to "see" and understand the receipt like a human accountant.
- **Structured Data:** Returning strict JSON outputs (Total, Tax, Merchant Name, Line Items) ready for database insertion.
- **Backend Ready:** Built with FastAPI, it's blazing fast, async-native, and provides automatic interactive documentation (Swagger UI).

## Tech Stack 🚀
- **Backend Framework**: `FastAPI` + `Uvicorn`
- **Vision AI**: `Google GenAI SDK` (Gemini 1.5 Flash Multimodal)
- **Data Validation**: `Pydantic`

## How to Run 🛠️

1. Clone the repository and navigate to the project directory:
```bash
git clone https://github.com/damarff/ai-invoice-ocr-api.git
cd ai-invoice-ocr-api
```

2. Create a virtual environment and install dependencies:
```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

3. Set your Gemini API Key in the `.env` file:
```env
GEMINI_API_KEY=your_google_ai_studio_api_key_here
```

4. Launch the FastAPI server:
```bash
uvicorn main:app --reload
```

## How to Test
Open your browser and navigate to `http://localhost:8000/docs` to access the interactive Swagger UI. You can upload an image directly from the browser and see the AI extract the data in real-time!
