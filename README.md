# IdealClima (Integra Link) — Home Assistant

Integrazione custom per Home Assistant del sistema di riscaldamento/raffrescamento
a pavimento **IdealClima (Integra Link)**.

## Stato attuale (v2)

Integrazione **cloud push**: si collega al gateway cloud `link.idealclima.eu`.

- **Stato in tempo reale** via Socket.IO (evento `data`, push dal server).
- **Comandi** via REST (`POST /command`).
- **Configurazione** tramite il contenuto del **QR code** dell'impianto (`id` + `hash`).

### Entità esposte

- `climate` — una per zona (temperatura giorno come setpoint, umidità, stagione come modalità HVAC).
- `number` — setpoint notte per zona.
- `select` — stagione dell'impianto (estate/inverno).
- `sensor` — temperatura massetto, punto di rugiada, ecc.

### Servizi

- `idealclima.get_raw_state` — stato grezzo ricevuto dal server (debug).
- `idealclima.send_command` — invio comando generico (`dev_type`, `dev_id`, `action`, `values`).

## Roadmap: controllo 100% locale

Obiettivo: comandare l'impianto **senza passare dal cloud**, usando il display
come bridge. Il display è un pannello Linux che parla Modbus RTU ai moduli ed è
un client MQTT del cloud (`idealclima.eu:1883`). L'idea è dirottare quel canale
MQTT su un broker locale (Mosquitto) e far dialogare Home Assistant direttamente
con il display, riutilizzando la logica delle entità di questa integrazione.

## Installazione

### Tramite Marketplace / HACS (consigliato)

1. In Home Assistant: **Marketplace** (ex HACS) → menu in alto a destra →
   **Custom repositories**.
2. Aggiungere `https://github.com/Sim0cYz/ha-idealclima` con categoria
   **Integration** e scaricare.
3. Riavviare Home Assistant.

Essendo la repo privata, l'account GitHub collegato al Marketplace deve avere
accesso al repository. Gli aggiornamenti compaiono nel Marketplace a ogni nuova
*release* pubblicata su GitHub.

### Manuale

Copiare la cartella `custom_components/idealclima/` in `config/custom_components/`
di Home Assistant e riavviare.

### Configurazione

Aggiungere l'integrazione da **Impostazioni → Dispositivi e servizi**, incollando
il contenuto JSON del QR code dell'impianto.
