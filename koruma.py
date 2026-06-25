import os
import re
import logging
from datetime import datetime, timedelta
from telegram import Update, ChatPermissions
from telegram.ext import Application, MessageHandler, CommandHandler, filters, ContextTypes
from aiohttp import web

# 1. LOGLAMA VE AYARLAR
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Yasaklı kelimeler listesi (Küçük harfle yazın)
YASAKLI_KELIMELER = ["oruspu", "amk", "ananı sikim", "sikim", "aq"] 

# Linkleri tespit etmek için Regex
LINK_REGEX = r'(https?://[^\s]+)|(www\.[^\s]+)|([a-zA-Z0-9-]+\.[a-zA-Z]{2,})'

# Üyelerin ihlal sayılarını ve isimlerini hafızada tutacak sözlük
ihlal_takip = {}

# ADMIN KONTROL YARDIMCI FONKSİYONU
async def admin_mi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    sohbet_id = update.message.chat_id
    kullanici_id = update.message.from_user.id
    uye_durumu = await context.bot.get_chat_member(sohbet_id, kullanici_id)
    return uye_durumu.status in ['creator', 'administrator']

# 2. OTOMATİK MESAJ KONTROL VE CEZA FONKSİYONU
async def mesaj_kontrol(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    mesaj_metni = update.message.text.lower()
    kullanici_id = update.message.from_user.id
    kullanici_adi = update.message.from_user.first_name
    mesaj_id = update.message.message_id
    sohbet_id = update.message.chat_id

    # Adminlerin mesajlarını kontrol etme
    uye_durumu = await context.bot.get_chat_member(sohbet_id, kullanici_id)
    if uye_durumu.status in ['creator', 'administrator']:
        return

    yasakli_tespit = any(kelime in mesaj_metni for kelime in YASAKLI_KELIMELER)
    link_tespit = re.search(LINK_REGEX, mesaj_metni)

    if yasakli_tespit or link_tespit:
        try:
            await context.bot.delete_message(chat_id=sohbet_id, message_id=mesaj_id)
            
            if kullanici_id not in ihlal_takip:
                ihlal_takip[kullanici_id] = {"isim": kullanici_adi, "sayi": 0}
            
            ihlal_takip[kullanici_id]["sayi"] += 1
            guncel_ihlal = ihlal_takip[kullanici_id]["sayi"]

            if guncel_ihlal >= 3:
                ihlal_takip[kullanici_id]["sayi"] = 0
                susturma_suresi = datetime.now() + timedelta(minutes=2)
                
                yasak_izinleri = ChatPermissions(
                    can_send_messages=False, can_send_audios=False, can_send_documents=False,
                    can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                    can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
                    can_add_web_page_previews=False
                )
                
                await context.bot.restrict_chat_member(
                    chat_id=sohbet_id, user_id=kullanici_id, permissions=yasak_izinleri, until_date=susturma_suresi
                )
                
                uyari_metni = f"🔇 **{kullanici_adi}**, kuralları 3 kez ihlal ettiğiniz için **2 dakika boyunca susturuldunuz!** Süre bitince hakkınız yenilenecektir."
                await context.bot.send_message(chat_id=sohbet_id, text=uyari_metni, parse_mode="Markdown")
            else:
                kalan_hak = 3 - guncel_ihlal
                uyari_metni = f"⚠️ **Uyarı {kullanici_adi}!** Grubumuzda reklam, link veya argo yasaktır. Mesajınız silindi. \nSusturulmamak için kalan hakkınız: **{kalan_hak}**"
                await context.bot.send_message(chat_id=sohbet_id, text=uyari_metni, parse_mode="Markdown")

        except Exception as e:
            logging.error(f"İşlem yapılırken hata oluştu: {e}")

# 3. YENİ ÜYE KATILDIĞINDA HOŞ GELDİN MESAJI
async def hos_geldin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    for yeni_uye in update.message.new_chat_members:
        # Eğer katılan üye botun kendisi değilse selamla
        if yeni_uye.id != context.bot.id:
            grup_adi = update.message.chat.title
            mesaj = f"🎉 **Hoş geldin {yeni_uye.first_name}!**\n\n**{grup_adi}** grubuna katıldığın için mutluyuz. Lütfen grupta link paylaşmamaya ve argo kelimeler kullanmamaya dikkat et. Keyifli sohbetler!"
            await update.message.reply_text(mesaj, parse_mode="Markdown")

# 4. CEZALARI LİSTELEME KOMUTU (/cezalar)
async def cezalar_listele(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await admin_mi(update, context):
        await update.message.reply_text("❌ Bu komutu sadece grup yöneticileri kullanabilir.")
        return

    aktif_ihlaller = {k: v for k, v in ihlal_takip.items() if v["sayi"] > 0}
    if not aktif_ihlaller:
        await update.message.reply_text("✅ Şu anda grupta aktif ihlal puanı olan üye bulunmuyor.")
        return

    rapor = "📊 **Güncel Üye İhlal Listesi:**\n\n"
    for uid, data in aktif_ihlaller.items():
        rapor += f"👤 **{data['isim']}** (ID: {uid}): {data['sayi']}/3 İhlal\n"
    
    await update.message.reply_text(rapor, parse_mode="Markdown")

# 5. MANUEL SUSTURMA KOMUTU (/sustur)
async def manuel_sustur(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await admin_mi(update, context):
        await update.message.reply_text("❌ Bu komutu sadece grup yöneticileri kullanabilir.")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("💡 Lütfen susturmak istediğiniz üyenin bir mesajını yanıtlayarak (Reply) `/sustur` yazın.")
        return

    hedef_kullanici = update.message.reply_to_message.from_user
    sohbet_id = update.message.chat_id

    try:
        susturma_suresi = datetime.now() + timedelta(minutes=15)
        yasak_izinleri = ChatPermissions(can_send_messages=False)
        
        await context.bot.restrict_chat_member(
            chat_id=sohbet_id, user_id=hedef_kullanici.id, permissions=yasak_izinleri, until_date=susturma_suresi
        )
        await update.message.reply_text(f"🔇 **{hedef_kullanici.first_name}**, yönetici tarafından **15 dakika boyunca susturuldu.**", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text("❌ Kullanıcı susturulamadı. Botun admin yetkisi eksik veya hedef kişi de bir admin olabilir.")

# 6. GRUPTAN ATMA KOMUTU (/at)
async def manuel_at(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await admin_mi(update, context):
        await update.message.reply_text("❌ Bu komutu sadece grup yöneticileri kullanabilir.")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("💡 Lütfen gruptan atmak istediğiniz üyenin bir mesajını yanıtlayarak (Reply) `/at` yazın.")
        return

    hedef_kullanici = update.message.reply_to_message.from_user
    sohbet_id = update.message.chat_id

    try:
        await context.bot.ban_chat_member(chat_id=sohbet_id, user_id=hedef_kullanici.id)
        await update.message.reply_text(f"🚷 **{hedef_kullanici.first_name}**, yönetici tarafından **gruptan atıldı!**", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text("❌ Kullanıcı gruptan atılamadı. Botun admin yetkisi eksik veya hedef kişi de bir admin olabilir.")

# 7. AFFETME / ENGEL KALDIRMA KOMUTU (/af)
async def manuel_af(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await admin_mi(update, context):
        await update.message.reply_text("❌ Bu komutu sadece grup yöneticileri kullanabilir.")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("💡 Lütfen engeli kaldırılacak üyenin (veya ilettiği) bir mesajını yanıtlayarak `/af` yazın.")
        return

    hedef_kullanici = update.message.reply_to_message.from_user
    sohbet_id = update.message.chat_id

    try:
        await context.bot.unban_chat_member(chat_id=sohbet_id, user_id=hedef_kullanici.id, only_if_banned=False)
        if hedef_kullanici.id in ihlal_takip:
            ihlal_takip[hedef_kullanici.id]["sayi"] = 0
            
        await update.message.reply_text(f"✅ **{hedef_kullanici.first_name}** affedildi! Yazma engeli ve gruptan banı kaldırıldı, ihlal puanları sıfırlandı.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ Engel kaldırılamadı. Hata: {e}")

# 8. BULUT SUNUCU İÇİN HTTP SUNUCUSU (Uyumama mekanizması)
async def handle_ping(request):
    return web.Response(text="Bot Aktif ve Uyuyor Değil!")

async def start_web_server():
    app = web.Application()
    app.router.add_get('/', handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()

# 9. ARKA PLANDA ÇALIŞMA VE TETİKLEME AYARLARI (Sorduğunuz Bölüm)
def main():
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
    if not TOKEN:
        raise ValueError("Lütfen TELEGRAM_TOKEN çevre değişkenini tanımlayın!")

    application = Application.builder().token(TOKEN).build()
    
    # Komut yöneticileri
    application.add_handler(CommandHandler("cezalar", cezalar_listele))
    application.add_handler(CommandHandler("sustur", manuel_sustur))
    application.add_handler(CommandHandler("at", manuel_at))
    application.add_handler(CommandHandler("af", manuel_af))
    
    # Yeni üye katılımını dinleyen yönetici
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, hos_geldin))
    
    # Normal mesajları dinleyen yönetici
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, mesaj_kontrol))
    
    # Sorduğunuz tetikleme ve döngü satırları buradadır:
    application.loop.create_task(start_web_server())
    print("Gelişmiş grup koruma botu çalışıyor...")
    application.run_polling()

if __name__ == '__main__':
    main()
