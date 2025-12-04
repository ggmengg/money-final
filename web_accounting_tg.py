import streamlit as st
import sqlite3
import pandas as pd
import datetime
import matplotlib.pyplot as plt
import hashlib
import requests 

# 頁面標題設定
st.set_page_config(page_title="雲端記帳本 (Telegram版)", layout="wide", page_icon="✈️")

# --- Telegram 發送函數 ---
def send_telegram_msg(token, chat_id, message):
    if not token or not chat_id:
        return False, "設定不完整"
    
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = {"chat_id": chat_id, "text": message}
    try:
        r = requests.post(url, data=data)
        if r.status_code == 200:
            return True, "發送成功"
        else:
            return False, f"發送失敗: {r.text}"
    except Exception as e:
        return False, str(e)

# --- 資料庫設定 (使用新的資料庫 finance_tg.db) ---
DB_NAME = 'finance_tg.db' 

def make_hashes(password):
    return hashlib.sha256(str.encode(password)).hexdigest()

def check_hashes(password, hashed_text):
    return make_hashes(password) == hashed_text

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    # 建立 users 表 (欄位改為 tg_token 和 chat_id)
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (username TEXT PRIMARY KEY, password TEXT, tg_token TEXT, chat_id TEXT, notify_time TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions
                 (id INTEGER PRIMARY KEY, type TEXT, amount REAL, category TEXT, date TEXT, user TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS goals
                 (id INTEGER PRIMARY KEY, target_amount REAL, user TEXT)''')
    conn.commit()
    conn.close()

def run_command(command, params=()):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute(command, params)
    conn.commit()
    conn.close()

def run_query(query, params=()):
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query(query, conn, params=params)
    conn.close()
    return df

def add_user(username, password):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE username =?', (username,))
    if c.fetchone(): return False
    # 初始化
    c.execute('INSERT INTO users(username, password, tg_token, chat_id, notify_time) VALUES (?,?,?,?,?)', 
              (username, make_hashes(password), '', '', ''))
    c.execute('INSERT INTO goals(target_amount, user) VALUES (?,?)', (0, username))
    conn.commit()
    return True

def login_user(username, password):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE username =?', (username,))
    data = c.fetchall()
    conn.close()
    if data and check_hashes(password, data[0][1]): return True
    return False

def safe_calculate(expression):
    try:
        allowed = set('0123456789.+-*/() ')
        if not set(expression).issubset(allowed): return None
        return float(eval(expression))
    except: return None

# --- 主程式 ---
init_db()

if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False

if not st.session_state['logged_in']:
    st.title("✈️ 雲端記帳本 (Telegram版)")
    choice = st.sidebar.selectbox("請選擇", ["登入", "註冊新帳號"])
    
    if choice == "登入":
        st.subheader("使用者登入")
        user = st.text_input("帳號")
        pwd = st.text_input("密碼", type='password')
        if st.button("登入"):
            if login_user(user, pwd):
                st.session_state['logged_in'] = True
                st.session_state['username'] = user
                st.rerun()
            else:
                st.error("帳號或密碼錯誤")
                
    elif choice == "註冊新帳號":
        st.subheader("註冊")
        new_u = st.text_input("帳號")
        new_p = st.text_input("密碼", type='password')
        if st.button("註冊"):
            if add_user(new_u, new_p):
                st.success("註冊成功！請切換到登入頁面")
            else:
                st.error("帳號已存在")

else:
    user = st.session_state['username']
    with st.sidebar:
        st.write(f"👤 Hi, **{user}**")
        if st.button("登出"):
            st.session_state['logged_in'] = False
            st.rerun()
        st.divider()
        menu = st.radio("功能導航", ["📝 記帳輸入", "🗑️ 管理紀錄", "📊 年度報表", "💡 財務建議", "⚙️ 設定與提醒"])

    # 1. 記帳
    if menu == "📝 記帳輸入":
        st.header("新增收支紀錄")
        with st.form("entry_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                date_input = st.date_input("日期", datetime.date.today())
                type_input = st.selectbox("類型", ["支出", "收入"])
            with col2:
                base_categories = ["早餐", "午餐", "晚餐", "飲料", "交通", "娛樂", "購物", "房租", "薪水"]
                cat_selection = st.selectbox("選擇類別", base_categories + ["(自訂...)"])
                custom_cat = st.text_input("自訂類別")
            
            amount_str = st.text_input("金額 (支援計算機，如: 50+10)")

            if st.form_submit_button("儲存紀錄"):
                final_category = custom_cat if cat_selection == "(自訂...)" else cat_selection
                final_amount = safe_calculate(amount_str)

                if final_amount is None:
                    st.error("❌ 金額格式錯誤")
                elif not final_category:
                    st.error("❌ 請輸入類別")
                else:
                    run_command("INSERT INTO transactions (type, amount, category, date, user) VALUES (?,?,?,?,?)",
                                (type_input, final_amount, final_category, date_input, user))
                    st.toast(f"✅ 已儲存：{final_category} ${final_amount}")

        st.subheader("最近 5 筆紀錄")
        df_recent = run_query("SELECT date as 日期, type as 類型, category as 類別, amount as 金額 FROM transactions WHERE user=? ORDER BY date DESC, id DESC LIMIT 5", (user,))
        st.dataframe(df_recent, use_container_width=True)

    # 2. 管理
    elif menu == "🗑️ 管理紀錄":
        st.header("管理紀錄")
        df = run_query("SELECT id, date, type, category, amount FROM transactions WHERE user=? ORDER BY date DESC", (user,))
        if not df.empty:
            st.dataframe(df, use_container_width=True)
            to_del = st.selectbox("選擇刪除 ID", df['id'].tolist())
            if st.button("確認刪除", type="primary"):
                run_command("DELETE FROM transactions WHERE id=? AND user=?", (to_del, user))
                st.success("已刪除")
                st.rerun()
        else:
            st.info("無紀錄")

    # 3. 報表
    elif menu == "📊 年度報表":
        st.header("年度分析")
        year = st.number_input("年份", value=datetime.date.today().year)
        df = run_query("SELECT * FROM transactions WHERE date LIKE ? AND user=?", (f'{year}%', user))
        if not df.empty:
            df['date'] = pd.to_datetime(df['date'])
            df['month'] = df['date'].dt.month
            monthly = df.groupby(['month', 'type'])['amount'].sum().unstack(fill_value=0)
            for t in ['收入', '支出']: 
                if t not in monthly: monthly[t] = 0
            monthly['盈餘'] = monthly['收入'] - monthly['支出']
            fig, ax = plt.subplots(figsize=(10, 4))
            colors = ['#4CAF50' if x>=0 else '#F44336' for x in monthly['盈餘']]
            bars = ax.bar(monthly.index, monthly['盈餘'], color=colors)
            ax.axhline(0, color='black')
            ax.set_xticks(range(1, 13))
            for bar in bars:
                h = bar.get_height()
                if h!=0: ax.text(bar.get_x()+bar.get_width()/2, h, f'{int(h)}', ha='center', va='bottom' if h>0 else 'top')
            st.pyplot(fig)
        else:
            st.info("無資料")

    # 4. 建議
    elif menu == "💡 財務建議":
        st.header("本月概況")
        m_str = datetime.date.today().strftime("%Y-%m")
        df = run_query("SELECT type, amount FROM transactions WHERE date LIKE ? AND user=?", (f'{m_str}%', user))
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT target_amount FROM goals WHERE user=?", (user,))
        res = c.fetchone(); target = res[0] if res else 0; conn.close()
        inc = df[df['type']=='收入']['amount'].sum()
        exp = df[df['type']=='支出']['amount'].sum()
        bal = inc - exp
        c1, c2, c3 = st.columns(3)
        c1.metric("收入", int(inc))
        c2.metric("支出", int(exp))
        c3.metric("結餘", int(bal), delta=f"目標 {int(target)}")

    # 5. 設定 (這裡就是您截圖的地方，我已經改成 Telegram 了)
    elif menu == "⚙️ 設定與提醒":
        st.header("Telegram 提醒設定") # <--- 這裡改了
        
        st.markdown("""
        **如何取得設定值？**
        1. 在 Telegram 搜尋 `@BotFather` 建立機器人，取得 **Token**。
        2. 搜尋您的機器人 ID 並按 Start。
        3. 透過瀏覽器取得您的 **Chat ID**。
        """)
        
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT tg_token, chat_id, notify_time FROM users WHERE username=?", (user,))
        res = c.fetchone()
        cur_token, cur_chat, cur_time = res[0], res[1], res[2]
        conn.close()

        with st.form("tg_form"):
            token = st.text_input("機器人 Token", value=cur_token, type="password") # <--- 這裡改了
            chat_id = st.text_input("Chat ID", value=cur_chat) # <--- 這裡改了
            
            # 時間設定
            def_t = datetime.time(20, 0)
            if cur_time:
                try: h, m = map(int, cur_time.split(":")); def_t = datetime.time(h, m)
                except: pass
            
            not_time = st.time_input("每日提醒時間", value=def_t)
            
            if st.form_submit_button("儲存並發送測試"):
                t_str = not_time.strftime("%H:%M")
                run_command("UPDATE users SET tg_token=?, chat_id=?, notify_time=? WHERE username=?", 
                            (token, chat_id, t_str, user))
                
                # 測試發送
                if token and chat_id:
                    ok, msg = send_telegram_msg(token, chat_id, f"連結成功！你好 {user}，我會在每天 {t_str} 提醒你記帳！")
                    if ok:
                        st.success("✅ 測試訊息發送成功！請檢查 Telegram")
                    else:
                        st.error(msg)
                else:
                    st.success("設定已儲存 (但資料不完整，無法測試發送)")