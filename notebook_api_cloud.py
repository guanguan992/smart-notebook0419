# -*- coding: utf-8 -*-
"""
智能记事本 - FastAPI 云端版本
AI: 通义千问 API
语音: 前端 Web Speech API（浏览器自带）
"""

import os, sqlite3, json
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
import dashscope
from dashscope import Generation

# 从配置文件或环境变量获取 API Key
def load_api_key():
    # 优先从 config.json 读取
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config = json.load(f)
                key = config.get("dashscope_api_key", "")
                if key and key != "YOUR_API_KEY_HERE":
                    return key
        except:
            pass
    # 其次从环境变量读取
    return os.environ.get("DASHSCOPE_API_KEY", "")

DASHSCOPE_API_KEY = load_api_key()
if DASHSCOPE_API_KEY:
    dashscope.api_key = DASHSCOPE_API_KEY
    print(f"[配置] 已加载 API Key: {DASHSCOPE_API_KEY[:8]}...")
else:
    print("[配置] 未配置 API Key，使用本地处理模式")

DB_FILE = "notebook.db"

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL,
            raw_text TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
            tag TEXT NOT NULL DEFAULT 'idea', category TEXT NOT NULL DEFAULT 'normal',
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)
    """)
    conn.commit()
    conn.close()
init_db()

def ai_summary(text: str) -> dict:
    """调用通义千问 API 生成标题和摘要"""
    if not DASHSCOPE_API_KEY:
        # 没有配置 API Key 时，使用本地处理
        title = text[:12] + "..." if len(text) > 12 else text
        summary = text[:50] + "..." if len(text) > 50 else text
        important = any(k in text for k in ["密码", "电话", "地址", "账号", "银行卡", "身份证", "门禁", "重要", "紧急", "截止"])
        return {"title": title, "summary": summary, "is_important": important}
    
    try:
        prompt = f"""请分析以下笔记内容，生成一个简短的标题（不超过10个字）和摘要（不超过30个字），并判断是否重要（包含密码、电话、地址、账号、银行卡、身份证、门禁、重要、紧急、截止等关键词为重要）。

笔记内容：
{text}

请用JSON格式回复，格式如下：
{{"title": "标题", "summary": "摘要", "important": true或false}}"""

        response = Generation.call(
            model='qwen-turbo',
            prompt=prompt,
            max_tokens=100
        )
        
        if response.status_code == 200:
            result_text = response.output.text.strip()
            # 尝试解析 JSON
            try:
                # 提取 JSON 部分
                if "{" in result_text and "}" in result_text:
                    json_str = result_text[result_text.find("{"):result_text.rfind("}")+1]
                    result = json.loads(json_str)
                    return {
                        "title": result.get("title", text[:10]),
                        "summary": result.get("summary", text[:30]),
                        "is_important": result.get("important", False)
                    }
            except:
                pass
        
        # API 调用失败，使用本地处理
        title = text[:12] + "..." if len(text) > 12 else text
        summary = text[:50] + "..." if len(text) > 50 else text
        important = any(k in text for k in ["密码", "电话", "地址", "账号", "银行卡", "身份证", "门禁", "重要", "紧急", "截止"])
        return {"title": title, "summary": summary, "is_important": important}
        
    except Exception as e:
        print(f"[AI错误] {e}")
        # 出错时使用本地处理
        title = text[:12] + "..." if len(text) > 12 else text
        summary = text[:50] + "..." if len(text) > 50 else text
        important = any(k in text for k in ["密码", "电话", "地址", "账号", "银行卡", "身份证", "门禁", "重要", "紧急", "截止"])
        return {"title": title, "summary": summary, "is_important": important}

# ============================================================
# FastAPI App
# ============================================================
app = FastAPI(title="智能记事本", version="cloud")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory="static"), name="static")

class CreateNote(BaseModel):
    user_id: str
    raw_text: str
    tag: str = "idea"

class UpdateNote(BaseModel):
    user_id: str
    tag: str | None = None
    completed: bool | None = None

@app.get("/")
async def root():
    return FileResponse("static/index.html")

@app.post("/api/notes")
async def create_note(data: CreateNote):
    if not data.raw_text.strip(): 
        raise HTTPException(status_code=400, detail="内容不能为空")
    
    ai = ai_summary(data.raw_text)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO notes (user_id,raw_text,title,summary,tag,category,completed,created_at,updated_at) VALUES (?,?,?,?,?,?,0,?,?)",
        (data.user_id, data.raw_text, ai["title"], ai["summary"], data.tag, "important" if ai["is_important"] else "normal", now, now))
    conn.commit()
    note_id = cursor.lastrowid
    conn.close()
    return {
        "id": note_id, 
        "title": ai["title"], 
        "summary": ai["summary"], 
        "tag": data.tag, 
        "category": "important" if ai["is_important"] else "normal", 
        "created_at": now, 
        "ai_note": "🔴重要" if ai["is_important"] else "✅已保存"
    }

@app.get("/api/notes")
async def get_notes(user_id: str, tag: str = "all", time_range: str = "all",
                     date_start: str = None, date_end: str = None):
    conn = get_db()
    query = "SELECT * FROM notes WHERE user_id = ?"
    params = [user_id]
    
    if tag != "all":
        query += " AND tag = ?"
        params.append(tag)
    
    if time_range == "today":
        query += " AND created_at LIKE ?"
        params.append(datetime.now().strftime("%Y-%m-%d") + "%")
    elif time_range == "week":
        query += " AND created_at >= ?"
        params.append(datetime.fromtimestamp(datetime.now().timestamp() - 7*86400).strftime("%Y-%m-%d %H:%M:%S"))
    elif time_range == "month":
        first_day = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        query += " AND created_at >= ?"
        params.append(first_day)
    elif time_range == "year":
        first_day = datetime.now().replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        query += " AND created_at >= ?"
        params.append(first_day)
    elif date_start and date_end:
        query += " AND created_at >= ? AND created_at <= ?"
        params.append(date_start + " 00:00:00")
        params.append(date_end + " 23:59:59")
    
    query += " ORDER BY created_at DESC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.delete("/api/notes/{note_id}")
async def delete_note(note_id: int, user_id: str):
    conn = get_db()
    n = conn.execute("DELETE FROM notes WHERE id=? AND user_id=?", (note_id, user_id)).rowcount
    conn.commit()
    conn.close()
    if n == 0:
        raise HTTPException(status_code=404, detail="笔记不存在")
    return {"ok": True}

@app.patch("/api/notes/{note_id}")
async def update_note(note_id: int, data: UpdateNote):
    updates, params = [], []
    if data.tag is not None:
        updates.append("tag=?")
        params.append(data.tag)
    if data.completed is not None:
        updates.append("completed=?")
        params.append(1 if data.completed else 0)
    updates.append("updated_at=?")
    params.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    params.extend([note_id, data.user_id])
    
    conn = get_db()
    n = conn.execute(f"UPDATE notes SET {','.join(updates)} WHERE id=? AND user_id=?", params).rowcount
    conn.commit()
    conn.close()
    if n == 0:
        raise HTTPException(status_code=404, detail="笔记不存在")
    return {"ok": True}

@app.get("/api/stats")
async def get_stats(user_id: str):
    conn = get_db()
    r = {
        "total": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=?", (user_id,)).fetchone()[0],
        "idea": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND tag='idea'", (user_id,)).fetchone()[0],
        "note": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND tag='note'", (user_id,)).fetchone()[0],
        "memo": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND tag='memo'", (user_id,)).fetchone()[0],
        "important": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND category='important'", (user_id,)).fetchone()[0],
        "completed": conn.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND completed=1", (user_id,)).fetchone()[0],
    }
    conn.close()
    return r

if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("智能记事本 - 云端版")
    print("http://localhost:8000")
    print("AI: 通义千问 API")
    print("=" * 50)
    uvicorn.run(app, host="0.0.0.0", port=8000)
