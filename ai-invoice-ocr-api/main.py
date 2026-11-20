import os
import json
import tempfile
from fastapi import FastAPI, File, UploadFile, HTTPException
from pydantic import BaseModel
from google import genai
from dotenv import load_dotenv

load_dotenv()

# Setup FastAPI App
app = FastAPI(
    title="AI Invoice OCR API",
    description="Backend API to extract structured financial data from Invoices/Receipts using Multimodal Vision AI.",
    version="1.0.0"
)

# Initialize Google GenAI client
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    print("WARNING: GEMINI_API_KEY is not set in the environment.")
else:
    client = genai.Client(api_key=api_key)

# Pydantic Schemas for Strict JSON Output
class InvoiceItem(BaseModel):
    item_name: str
    quantity: int
    price: float

class InvoiceData(BaseModel):
    merchant_name: str
    date: str
    total_amount: float
    tax_amount: float
    items: list[InvoiceItem]

@app.get("/")
def read_root():
    return {"status": "Online", "message": "AI Invoice OCR API is running. Go to /docs to test the API."}

@app.post("/extract-invoice/", response_model=InvoiceData)
async def extract_invoice(file: UploadFile = File(...)):
    """
    Upload an image of a receipt or invoice (JPG, PNG).
    The API will use Vision AI to extract the merchant, total, tax, and line items.
    """
    if not file.filename.lower().endswith(('.png', '.jpg', '.jpeg')):
        raise HTTPException(status_code=400, detail="Only PNG, JPG, and JPEG images are supported.")
    
    try:
        # 1. Save uploaded file temporarily
        file_extension = file.filename.split('.')[-1]
        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_extension}") as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name

        # 2. Upload to Gemini File API for Vision processing
        uploaded_gemini_file = client.files.upload(file=tmp_path)

        # 3. Prompt the AI
        prompt = """
        You are an expert accountant and OCR system.
        Analyze this invoice/receipt image and extract the information according to the strict JSON schema provided.
        If a field (like tax_amount) is not explicitly visible, put 0.0.
        Ensure dates are in YYYY-MM-DD format if possible.
        """

        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[uploaded_gemini_file, prompt],
            config=genai.types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=InvoiceData,
                temperature=0.1
            ),
        )

        # 4. Cleanup files from server and local temp
        client.files.delete(name=uploaded_gemini_file.name)
        os.unlink(tmp_path)

        # 5. Return the extracted data as a JSON dictionary
        extracted_data = json.loads(response.text)
        return extracted_data

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Processing Error: {str(e)}")
