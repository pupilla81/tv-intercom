# 🔴 Tally ATEM — guida d'uso del driver

Il driver `stt-tracker/tally_atem.py` legge da un mixer **Blackmagic ATEM** quali ingressi sono in PROGRAM e in PREVIEW, e li manda al server TV Intercom. Il server li trasforma in stato delle camere, usando la mappatura impostata in dashboard (SETTINGS → TALLY), e li manda ai telefoni degli operatori: rosso in onda, verde in preview.

```
ATEM ──(LAN, UDP 9910)──▶ tally_atem.py ──(WebSocket /ws/tally)──▶ server ──▶ operatori e regia
```

Il driver gira su un PC **nella stessa rete dell'ATEM**, non sul server. Provato con ATEM Mini Pro, protocollo 2.32.

---

## 1. Requisiti

- Python 3.11 o più recente
- Le due librerie del driver:
  ```bash
  python -m pip install PyATEMMax websockets
  ```
- PC collegato alla rete dell'ATEM, meglio via cavo
- Il **firewall** deve lasciare passare le risposte dell'ATEM: vedi il [capitolo 4](#4-firewall).

---

## 2. Avvio

Dalla cartella `stt-tracker`:

**Trovare l'ATEM** (se non conosci il suo IP), indicando le prime tre cifre della rete:
```bash
python tally_atem.py --scan 192.168.2 --dry-run
```

**Verificare la lettura senza toccare il server:**
```bash
python tally_atem.py --atem 192.168.2.85 --dry-run
```
Cambiando camera sul mixer devono comparire righe come `IN1:PROGRAM IN2:OFF IN3:PREVIEW IN4:OFF`. Si esce con Ctrl+C.

**In servizio, verso il server:**
```bash
python tally_atem.py --atem 192.168.2.85 --server wss://indirizzo-del-tuo-server
```
In dashboard, SETTINGS → TALLY, la sorgente passa a "live".

Se l'ATEM non risponde o la connessione si interrompe, il driver riprova da solo: spegnendo e riaccendendo il mixer, il tally torna appena l'ATEM è pronto, senza toccare il driver. Se il driver viene chiuso, entro circa 5 secondi i telefoni mostrano "TALLY ASSENTE": l'operatore non vede mai un falso "non sei in onda".

### Opzioni

| Opzione | A cosa serve | Default |
|---|---|---|
| `--atem IP` | Indirizzo del mixer | — |
| `--scan RETE` | Cerca l'ATEM nella rete indicata (es. `192.168.2`) | — |
| `--server URL` | Indirizzo WebSocket del server | da indicare sempre |
| `--dry-run` | Stampa il tally a console, senza server | — |
| `--dump` | Stampa lo stato del mixer ed esce (per diagnosi) | — |
| `--inputs N` | Quanti ingressi fisici controllare | 8 |
| `--me N` | Mix effect da leggere | 0 |
| `--timeout S` | Secondi di attesa per ogni tentativo di connessione | 5 |
| `--retries N` | Tentativi prima di arrendersi (0 = all'infinito) | 0 |
| `-v` / `-vv` | Dettagli del driver / anche ogni pacchetto dell'ATEM | — |

---

## 3. Mappatura ingressi → camere

Il driver manda lo stato **per ingresso dell'ATEM**. Quale camera corrisponde a quale ingresso si decide in dashboard, SETTINGS → TALLY (di default ingresso 1 → CAM 1, e così via). Si cambia durante lo show senza riavviare il driver. Una camera con un ingresso che il mixer non ha (es. CAM 5 su un ATEM a 4 ingressi) risulta "non assegnata", non "off".

---

## 4. Firewall

L'ATEM risponde al driver con una raffica di pacchetti UDP dalla porta **9910**. Se il firewall del PC ne blocca una parte, il driver si ferma con:

> connessione iniziata ma lo stato del mixer non è arrivato completo

Disattivare il firewall fa funzionare tutto, ma lascia il PC esposto: la soluzione giusta è **una regola che autorizzi solo Python a ricevere dall'ATEM**.

### Windows

È il caso più frequente. La prima volta che Python usa la rete, Windows chiede "Consenti accesso". Se la finestra viene chiusa, o si spunta solo un tipo di rete, Windows crea regole che **bloccano** `python.exe`, e una regola di blocco vince su qualunque autorizzazione. Inoltre i permessi valgono per tipo di rete: la rete dell'ATEM in un posto nuovo può essere classificata "Pubblica".

**1. Riattiva il firewall** se l'avevi spento per provare (Sicurezza di Windows → Firewall e protezione rete, oppure in PowerShell da amministratore):
```powershell
Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True
```

**2. Trova il Python che usa la rete.** In un terminale qualsiasi:
```bash
python -c "import sys; print(sys._base_executable)"
```
Esempio: `C:\Users\nome\AppData\Local\Programs\Python\Python312\python.exe`. Con un ambiente virtuale (venv) va indicato comunque questo percorso: è il Python di base a usare la rete. Dopo un aggiornamento di Python a una nuova versione il percorso cambia e la regola va rifatta.

**3. Controlla se ci sono regole che bloccano Python.** In PowerShell **da amministratore**:
```powershell
Get-NetFirewallRule -DisplayName "*python*" | Format-Table DisplayName, Direction, Action, Profile, Enabled
```
Le righe con `Action = Block` sono quelle create da Windows. Si disattivano così:
```powershell
Get-NetFirewallRule -DisplayName "*python*" | Where-Object Action -eq Block | Disable-NetFirewallRule
```

**4. Crea la regola**, sempre in PowerShell da amministratore, con il percorso del punto 2:
```powershell
New-NetFirewallRule -DisplayName "TV Intercom - tally ATEM" `
  -Direction Inbound -Action Allow -Protocol UDP -RemotePort 9910 `
  -RemoteAddress LocalSubnet -Profile Any `
  -Program "C:\Users\nome\AppData\Local\Programs\Python\Python312\python.exe"
```
Cosa autorizza: solo pacchetti UDP che arrivano dalla porta 9910 (quella dell'ATEM), solo da dispositivi della rete locale, solo per quel Python, su qualunque tipo di rete (`-Profile Any`, così funziona anche se Windows classifica la rete come Pubblica).

Per controllarla o toglierla:
```powershell
Get-NetFirewallRule -DisplayName "TV Intercom - tally ATEM"
Remove-NetFirewallRule -DisplayName "TV Intercom - tally ATEM"
```

**Con le finestre invece di PowerShell:** Win+R → `wf.msc` → Regole connessioni in entrata → Nuova regola → *Personalizzata* → *Percorso programma*: quello del punto 2 → Protocollo *UDP*, Porta remota *9910* → Ambito, indirizzi IP remoti: *Subnet locale* → *Consenti la connessione* → spunta Dominio, Privato e Pubblico → nome "TV Intercom - tally ATEM".

**Tipo di rete (facoltativo).** Per vedere come Windows ha classificato la rete dell'ATEM, e renderla Privata se è un PC di regia dedicato:
```powershell
Get-NetConnectionProfile
Set-NetConnectionProfile -InterfaceAlias "Ethernet" -NetworkCategory Private
```
(`Ethernet` è il nome della scheda che compare nel primo comando.)

### macOS

Il firewall di macOS è spento di default. Se è acceso (Impostazioni di Sistema → Rete → Firewall):

- l'opzione **"Blocca tutte le connessioni in entrata"** va disattivata, altrimenti nessuna regola basta;
- alla domanda "Vuoi che python accetti connessioni in entrata?" va risposto **Consenti**.

Da Terminale, trovato il percorso reale di Python:
```bash
python3 -c "import sys, os; print(os.path.realpath(sys._base_executable))"
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --add /percorso/di/python3
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp /percorso/di/python3
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --listapps
```
Con Python di Homebrew il percorso cambia a ogni aggiornamento: la regola va rifatta.

### Linux

Di solito non serve niente: i firewall di Linux lasciano passare le risposte a una connessione aperta dal PC. Se la rete ha regole restrittive:

- **ufw:**
  ```bash
  sudo ufw allow proto udp from 192.168.2.0/24 port 9910
  ```
- **firewalld** (rende "fidata" la rete dell'ATEM):
  ```bash
  sudo firewall-cmd --permanent --zone=trusted --add-source=192.168.2.0/24
  sudo firewall-cmd --reload
  ```

Sostituisci `192.168.2.0/24` con la rete dell'ATEM.

---

## 5. Problemi comuni

| Messaggio del driver | Causa probabile | Cosa fare |
|---|---|---|
| `nessuna risposta` | IP sbagliato, PC su un'altra rete, firewall | Controlla l'IP con `--scan` e il [capitolo 4](#4-firewall) |
| `risponde ma la connessione non parte` | Firewall | [Capitolo 4](#4-firewall) |
| `stato del mixer non è arrivato completo` | Versione vecchia del driver; se si ripete con quella aggiornata, firewall che blocca parte dei pacchetti | Aggiorna il driver, poi [capitolo 4](#4-firewall) |
| Si collega solo dopo molti tentativi | Versione vecchia del driver (bug di PyATEMMax, vedi sotto) | Aggiorna il driver |
| `--scan` trova più ATEM consecutivi | Versione vecchia del driver | Aggiorna il driver |
| Tutti gli ingressi sempre `OFF` | Versione vecchia del driver | Aggiorna il driver |
| `[stream:?]` | Lo stato dello streaming non è letto da PyATEMMax | Non influisce sul tally |

Per una diagnosi dettagliata: `python tally_atem.py --atem IP --dry-run --retries 1 -vv` mostra ogni pacchetto ricevuto dall'ATEM.

---

## 6. Limiti noti

- **Bug di PyATEMMax 1.0b9, corretto dal driver:** la libreria non esegue mai il proprio gestore del comando che chiude lo stato iniziale del mixer (`InCm`). Senza correzione la connessione riesce solo se l'ATEM manda per caso un pacchetto vuoto subito dopo, cosa rara quando trasmette il timecode: a volte al primo tentativo, a volte al quindicesimo. Il driver aggiunge il gestore mancante all'avvio.

- **Stream ON AIR:** l'ATEM lo trasmette, ma PyATEMMax non sa leggerlo. L'indicatore in dashboard resta "—".
- **Comandi sconosciuti:** i firmware recenti mandano comandi che PyATEMMax non conosce. Il driver li ignora: non servono per il tally.
