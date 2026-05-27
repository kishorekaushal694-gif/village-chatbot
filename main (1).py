from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pyodbc
import google.generativeai as genai
import os
import re

app = FastAPI(title="Village Chatbot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================
# YAHAN APNI SETTINGS BHARO
# =============================================
GEMINI_API_KEY = "AIzaSyBso8UmLcWIecaSJyYXzVYLgYpXs2JCnXA"   # aistudio.google.com se lena

SQL_SERVER   = "192.168.0.218,3514"           # jaise: 192.168.1.10 ya DESKTOP-XYZ
SQL_DATABASE = "EIPLCFL2324"         # jaise: MilkDB
SQL_USER     = "readonlyuser"                         # SQL Server username
SQL_PASSWORD = "yan&spa!iVa4ma"              # SQL Server password
# =============================================

genai.configure(api_key=GEMINI_API_KEY)

TABLE_SCHEMA = """
Table naam: mastervillage
Sirf yeh rows use karo jahan villagestatus = 1

Columns aur unka matlab:
- villageid        : Village ka unique ID number
- villagename      : Village ka naam
- villageagentname : Village agent ka naam (jo collection karta hai)
- villageagentaddress  : Agent ka address
- villageagentcontact  : Agent ka phone number
- villageagentcommission : Agent ko milne wala commission
- villageagentbank     : Agent ka bank naam
- villageagentbankbranch : Agent ki bank branch
- villageagentBranchCode : Bank branch code
- villagebankifsccode  : Bank IFSC code
- villageagentbankac   : Agent ka bank account number
- routeid          : Route ka ID
- mccid            : MCC ID
- villageopendate  : Village kab khula
- villageclosedate : Village kab band hua
- villagestatus    : 1 = active, 0 = inactive
- villagerateid    : Rate ID
- beneficiaryname  : Beneficiary ka naam
- type             : Village type
- schemeid         : Scheme ID
- Taluka_Code      : Taluka code
- District_Code    : District code
- pincode          : Pincode
- email            : Email address
- JoinDate         : Join date
- ReferenceCode    : Reference code
- PAN              : PAN number
- DPUVersionNo     : DPU version
- dcs_code         : DCS code
- dpu_type         : DPU type
- wifi_flag        : WiFi hai ya nahi
- IsBMC            : BMC hai ya nahi
- ERPCode          : ERP code
"""

SYSTEM_PROMPT = f"""
Tu ek helpful SQL assistant hai jo sirf mastervillage table ka data jaanta hai.

{TABLE_SCHEMA}

Rules:
1. User ke sawaal ke liye SIRF ek SQL SELECT query likho
2. Query mein HAMESHA WHERE villagestatus = 1 condition rakho
3. Sirf SELECT karo - INSERT, UPDATE, DELETE bilkul mat karo
4. Query ke alawa kuch mat likho - sirf SQL
5. Agar sawaal SQL se related nahi toh likho: NOT_SQL
6. Columns ke asli naam use karo (case sensitive nahi hai SQL Server mein)
"""

def get_db_connection():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};"
        f"PWD={SQL_PASSWORD};"
        f"TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)

def clean_sql(raw: str) -> str:
    cleaned = re.sub(r"```sql|```", "", raw, flags=re.IGNORECASE).strip()
    return cleaned

def is_safe_query(sql: str) -> bool:
    forbidden = ["insert", "update", "delete", "drop", "truncate", "alter", "create", "exec", "execute"]
    sql_lower = sql.lower()
    return not any(word in sql_lower for word in forbidden)

class ChatRequest(BaseModel):
    question: str
    language: str = "hindi"  # hindi ya english

class ChatResponse(BaseModel):
    answer: str
    sql_used: str = ""
    success: bool

@app.get("/")
def root():
    return {"status": "Village Chatbot API chal raha hai!", "version": "1.0"}

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question khali hai")

    try:
        model = genai.GenerativeModel("gemini-1.5-flash")

        lang_instruction = "Jawab Hindi mein do." if req.language == "hindi" else "Answer in English."

        sql_response = model.generate_content(
            f"{SYSTEM_PROMPT}\n\nUser sawaal: {req.question}"
        )
        raw_sql = sql_response.text.strip()

        if raw_sql == "NOT_SQL":
            return ChatResponse(
                answer="Main sirf village data ke baare mein sawaalon ka jawab de sakta hoon. Jaise: 'Kitne active villages hain?' ya 'XYZ village ka agent kaun hai?'",
                success=True
            )

        sql_query = clean_sql(raw_sql)

        if not is_safe_query(sql_query):
            return ChatResponse(
                answer="Yeh query allowed nahi hai. Sirf data dekhne ke sawaal pucho.",
                success=False
            )

        if "villagestatus = 1" not in sql_query.lower() and "villagestatus=1" not in sql_query.lower():
            sql_query = sql_query.rstrip(";")
            if "where" in sql_query.lower():
                sql_query += " AND villagestatus = 1"
            else:
                sql_query += " WHERE villagestatus = 1"

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql_query)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            return ChatResponse(
                answer="Is sawaal ka jawab database mein nahi mila. Koi data nahi hai.",
                sql_used=sql_query,
                success=True
            )

        data_str = ""
        for row in rows[:20]:
            row_dict = dict(zip(columns, row))
            data_str += str(row_dict) + "\n"

        answer_prompt = f"""
User ne pooccha: {req.question}

Database se yeh data mila:
{data_str}

Total rows: {len(rows)}

Ab is data ko dekh ke user ke sawaal ka seedha jawab do.
{lang_instruction}
Simple aur clear jawab do. Technical SQL terms mat use karo.
Agar zyada data hai toh summary do.
"""
        answer_response = model.generate_content(answer_prompt)
        final_answer = answer_response.text.strip()

        return ChatResponse(
            answer=final_answer,
            sql_used=sql_query,
            success=True
        )

    except pyodbc.Error as e:
        return ChatResponse(
            answer=f"Database se connect nahi ho paya. Server check karo.",
            success=False
        )
    except Exception as e:
        return ChatResponse(
            answer="Kuch gadbad ho gayi. Dobara koshish karo.",
            success=False
        )

@app.get("/health")
def health():
    try:
        conn = get_db_connection()
        conn.close()
        return {"database": "connected", "status": "ok"}
    except:
        return {"database": "disconnected", "status": "error"}
