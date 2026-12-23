import os, sqlite3, asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from dotenv import load_dotenv
load_dotenv()
TZ=ZoneInfo(os.getenv('TZ','Europe/Moscow'))
ADMIN=int(os.getenv('ADMIN_ID','0'))
db=sqlite3.connect('barber.sqlite3')
db.execute('CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY, user INTEGER, service TEXT, master TEXT, start TEXT, duration INTEGER, price INTEGER, status TEXT DEFAULT "active", reminded INTEGER DEFAULT 0)')
db.commit()
SERVICES=[('Мужская стрижка',1000,60),('Борода',500,30),('Стрижка + борода',1400,90)]
MASTERS=['Мастер 1','Мастер 2']
dp=Dispatcher()
def now(): return datetime.now(TZ).replace(tzinfo=None)
def kb(items): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=c)] for t,c in items])
def free(master,start,duration):
    if start<=now() or start+timedelta(minutes=duration)>start.replace(hour=20,minute=0): return False
    for s,d in db.execute('SELECT start,duration FROM bookings WHERE master=? AND status IN ("active","confirmed") AND substr(start,1,10)=?',(master,start.date().isoformat())):
        old=datetime.fromisoformat(s)
        if start<old+timedelta(minutes=d) and old<start+timedelta(minutes=duration): return False
    return True
@dp.message(CommandStart())
async def home(m:Message):
    await m.answer('Добро пожаловать! Выберите действие.',reply_markup=kb([('Записаться','book'),('Мои записи','mine'),('Услуги и цены','prices')]))
@dp.callback_query(F.data=='book')
async def book(c:CallbackQuery):
    await c.answer(); await c.message.answer('Выберите услугу',reply_markup=kb([(f'{s} — {p} ₽',f's:{i}') for i,(s,p,d) in enumerate(SERVICES)]))
@dp.callback_query(F.data=='prices')
async def prices(c:CallbackQuery):
    await c.answer(); await c.message.answer('\n'.join(f'{s}: {p} ₽, {d} мин.' for s,p,d in SERVICES))
@dp.callback_query(F.data.startswith('s:'))
async def master(c:CallbackQuery):
    await c.answer(); i=int(c.data.split(':')[1]); await c.message.answer('Выберите мастера',reply_markup=kb([(m,f'm:{i}:{j}') for j,m in enumerate(MASTERS)]))
@dp.callback_query(F.data.startswith('m:'))
async def day(c:CallbackQuery):
    await c.answer(); _,i,j=c.data.split(':'); await c.message.answer('Выберите дату',reply_markup=kb([((now()+timedelta(days=k)).strftime('%d.%m'),f'd:{i}:{j}:{(now()+timedelta(days=k)).date().isoformat()}') for k in range(7)]))
@dp.callback_query(F.data.startswith('d:'))
async def slots(c:CallbackQuery):
    await c.answer(); _,i,j,date=c.data.split(':'); i,j=int(i),int(j); items=[]
    for k in range(20):
        start=datetime.fromisoformat(date)+timedelta(hours=10,minutes=k*30)
        if free(MASTERS[j],start,SERVICES[i][2]): items.append((start.strftime('%H:%M'),f'b:{i}:{j}:{start.isoformat(timespec="minutes")}'))
    await c.message.answer('Свободное время' if items else 'Нет свободного времени. Выберите другую дату.',reply_markup=kb(items) if items else kb([('Начать заново','book')]))
@dp.callback_query(F.data.startswith('b:'))
async def preview(c:CallbackQuery):
    await c.answer(); _,i,j,s=c.data.split(':',3); name,p,d=SERVICES[int(i)]; await c.message.answer(f'{name}, {MASTERS[int(j)]}, {s.replace("T"," ")}, {p} ₽',reply_markup=kb([('Подтвердить',f'yes:{i}:{j}:{s}'),('Выбрать другое время','book')]))
@dp.callback_query(F.data.startswith('yes:'))
async def confirm(c:CallbackQuery):
    _,i,j,s=c.data.split(':',3); name,p,d=SERVICES[int(i)]; master=MASTERS[int(j)]; start=datetime.fromisoformat(s)
    if not free(master,start,d): await c.answer('Время уже занято',show_alert=True); return
    db.execute('INSERT INTO bookings(user,service,master,start,duration,price) VALUES(?,?,?,?,?,?)',(c.from_user.id,name,master,start.isoformat(),d,p)); db.commit()
    await c.answer('Запись создана'); await c.message.edit_text(f'Вы записаны: {name}, {master}, {start:%d.%m %H:%M}.')
    if ADMIN:
        try: await c.bot.send_message(ADMIN,f'Новая запись: {name}, {master}, {start:%d.%m %H:%M}, клиент {c.from_user.id}')
        except Exception: pass
@dp.callback_query(F.data=='mine')
async def mine(c:CallbackQuery):
    await c.answer(); rows=db.execute('SELECT id,service,master,start FROM bookings WHERE user=? AND status IN ("active","confirmed") AND start>? ORDER BY start',(c.from_user.id,now().isoformat())).fetchall()
    await c.message.answer('Ваши записи' if rows else 'Активных записей нет',reply_markup=kb([(f'{s[5:16].replace("T"," ")} {m} — отменить',f'cancel:{i}') for i,n,m,s in rows]) if rows else None)
@dp.callback_query(F.data.startswith('cancel:'))
async def cancel(c:CallbackQuery):
    i=int(c.data.split(':')[1]); cur=db.execute('UPDATE bookings SET status="cancelled" WHERE id=? AND user=? AND status IN ("active","confirmed") AND start>?',(i,c.from_user.id,now().isoformat())); db.commit(); await c.answer('Отменено' if cur.rowcount else 'Запись недоступна',show_alert=True)
@dp.callback_query(F.data.startswith('attend:'))
async def attend(c:CallbackQuery):
    i=int(c.data.split(':')[1]); cur=db.execute('UPDATE bookings SET status="confirmed" WHERE id=? AND user=? AND status="active" AND start>?',(i,c.from_user.id,now().isoformat())); db.commit(); await c.answer('Подтверждено' if cur.rowcount else 'Запись недоступна',show_alert=True)
@dp.message(Command('id'))
async def ident(m:Message): await m.answer(str(m.from_user.id))
@dp.message(Command('report'))
async def report(m:Message):
    if m.from_user.id!=ADMIN: return
    rows=db.execute('SELECT master,status,COUNT(*),SUM(price) FROM bookings WHERE substr(start,1,10)=? GROUP BY master,status',(now().date().isoformat(),)).fetchall()
    await m.answer('Записи за сегодня (суммы плановые, не фактическая выручка):\n'+('\n'.join(f'{a}: {b}, {c} записей, {d} ₽' for a,b,c,d in rows) or 'Нет записей'))
async def reminders(bot):
    while True:
        for i,u,n,m,s in db.execute('SELECT id,user,service,master,start FROM bookings WHERE reminded=0 AND status IN ("active","confirmed") AND start>? AND start<=?',(now().isoformat(),(now()+timedelta(hours=2)).isoformat())).fetchall():
            try:
                await bot.send_message(u,f'Напоминаем о записи: {n}, {m}, {s[11:16]}',reply_markup=kb([('Подтвердить визит',f'attend:{i}'),('Отменить',f'cancel:{i}')]))
                db.execute('UPDATE bookings SET reminded=1 WHERE id=?',(i,)); db.commit()
            except Exception: pass
        await asyncio.sleep(60)
async def main():
    bot=Bot(os.environ['BOT_TOKEN']); task=asyncio.create_task(reminders(bot))
    try: await dp.start_polling(bot)
    finally: task.cancel(); await asyncio.gather(task,return_exceptions=True)
if __name__=='__main__': asyncio.run(main())
