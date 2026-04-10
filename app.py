from flask import Flask, render_template, request, redirect, url_for, session, flash
import xml.etree.ElementTree as ET

app = Flask(__name__)
app.secret_key = 'cok_gizli_anahtar_buraya_rastgele_birsey_yaz'  # Güvenlik için şart

# --- MÜŞTERİ LİSTESİ (Parayı veren buraya eklenir) ---
KULLANICILAR = {
    "admin": "12345",         # Sen
    "muhasebeci1": "sifre1",  # İlk Müşterin
    "deneme": "demo"          # Demo hesabı
}

# --- YARDIMCI FONKSİYONLAR (ALGORİTMA) ---
ns = {
    'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
    'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
    'inv': 'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2'
}

def vkn_dogrula(vkn):
    if len(vkn) != 10 or not vkn.isdigit(): return False
    if vkn == "1111111111": return False # Test amaçlı yasaklı
    # GIB ve Koçtaş gibi istisnalar için whitelist (izin listesi)
    if vkn in ["9040010474", "3010085934"]: return True
    
    toplam = 0
    for i in range(9):
        hane = int(vkn[i])
        n1 = (hane + (9 - i)) % 10
        if n1 == 0: n2 = 0
        else: n2 = (n1 * (2 ** (9 - i))) % 9
        if n1 != 0 and n2 == 0: n2 = 9
        toplam += n2
    kontrol_basamagi = (10 - (toplam % 10)) % 10
    return kontrol_basamagi == int(vkn[9])

def tckn_dogrula(tckn):
    if len(tckn) != 11 or not tckn.isdigit() or tckn[0] == '0': return False
    digits = [int(d) for d in tckn]
    odd_sum = sum(digits[0:9:2])
    even_sum = sum(digits[1:8:2])
    c10 = ((odd_sum * 7) - even_sum) % 10
    c11 = sum(digits[:10]) % 10
    return c10 == digits[9] and c11 == digits[10]

def fatura_analiz_et(dosya):
    hatalar = []
    fatura_no = "Belirsiz"
    try:
        tree = ET.parse(dosya)
        root = tree.getroot()
        try:
            fatura_no = root.find(".//cbc:ID", ns).text
            satici_adi = root.find(".//cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name", ns).text
            vergi_node = root.find(".//cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID", ns)
            if vergi_node is None:
                vergi_node = root.find(".//cac:AccountingSupplierParty/cac:Party/cac:PartyIdentification/cbc:ID", ns)
            vergi_no = vergi_node.text if vergi_node is not None else "Bulunamadı"
        except:
            satici_adi = "Bilinmeyen Satıcı"; vergi_no = "Bulunamadı"

        try:
            toplam_odenecek = float(root.find(".//cac:LegalMonetaryTotal/cbc:PayableAmount", ns).text)
            matrah = float(root.find(".//cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", ns).text)
            kdv_tutari = float(root.find(".//cac:TaxTotal/cbc:TaxAmount", ns).text)
        except AttributeError:
            return fatura_no, ["❌ Kritik Hata: Fatura tutar alanları okunamadı!"]

        hatalar.append(f"ℹ️ Firma: {satici_adi}")
        hatalar.append(f"ℹ️ Vergi/TC No: {vergi_no}")

        if len(vergi_no) == 10:
            if vkn_dogrula(vergi_no): hatalar.append("🟢 Vergi Numarası (VKN) geçerli ve doğru.")
            else: hatalar.append(f"🔴 KRİTİK HATA: {vergi_no} numaralı VKN algoritmik olarak hatalı! Sahte olabilir.")
        elif len(vergi_no) == 11:
            if tckn_dogrula(vergi_no): hatalar.append("🟢 TC Kimlik Numarası geçerli.")
            else: hatalar.append(f"🔴 KRİTİK HATA: {vergi_no} numaralı TCKN algoritmik olarak hatalı!")
        else: hatalar.append(f"⚠️ Uyarı: Vergi numarası formatı standart dışı ({len(vergi_no)} hane).")

        hesaplanan_toplam = matrah + kdv_tutari
        if abs(hesaplanan_toplam - toplam_odenecek) > 0.01:
            fark = toplam_odenecek - hesaplanan_toplam
            hatalar.append(f"🔴 MATEMATİK HATASI: Toplam tutmuyor. Fark: {fark:.2f}")
        else: hatalar.append("🟢 Matematik hesaplaması doğru.")

        if matrah > 0:
            oran = (kdv_tutari / matrah) * 100
            if any(abs(oran - x) < 0.1 for x in [1, 10, 20]): hatalar.append(f"🟢 KDV Oranı: %{oran:.0f} (Standart)")
            else: hatalar.append(f"⚠️ DİKKAT: KDV oranı (%{oran:.2f}) standart dışı.")

        return fatura_no, hatalar
    except Exception as e: return "HATA", [f"Dosya işlenirken hata: {str(e)}"]

# --- ROUTE VE GİRİŞ İŞLEMLERİ ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username in KULLANICILAR and KULLANICILAR[username] == password:
            session['logged_in'] = True
            session['username'] = username
            return redirect(url_for('index'))
        else:
            error = 'Hatalı kullanıcı adı veya şifre!'
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/', methods=['GET', 'POST'])
def index():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    sonuc = None; fatura_no = None
    if request.method == 'POST':
        file = request.files.get('file')
        if file and file.filename != '':
            fatura_no, sonuc = fatura_analiz_et(file)
    return render_template('index.html', sonuc=sonuc, fatura_no=fatura_no)

if __name__ == '__main__':
    app.run(debug=True)