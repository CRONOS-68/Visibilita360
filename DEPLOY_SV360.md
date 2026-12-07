# Pubblicare la pagina Studio Virtuale 360 su sv360.it (server Hetzner)

La pagina è statica: la cartella `sv360/` (index.html, fonts.css, fonts/, video/).
Dominio registrato su Register.it, server su Hetzner con nginx.

## Prima di cominciare: compilare `CONFIG`
In `sv360/index.html`, in fondo, `CONFIG`: numero demo (`DEMO_PHONE`), link call
(`BOOKING_URL`), prezzi, sede dei dati (`DATA_LOCATION`), email. Senza numero demo e link
call i pulsanti rimandano al fondo pagina.

## 1. DNS su Register.it
Nella gestione DNS di `sv360.it` aggiungere (IP = indirizzo del server Hetzner):

| Tipo | Nome | Valore |
|------|------|--------|
| A    | @    | IP IPv4 del server |
| A    | www  | IP IPv4 del server |
| AAAA | @ e www | IP IPv6 del server (solo se il server lo usa) |

Non toccare gli eventuali record MX (posta). Attendere la propagazione (da pochi minuti a
qualche ora). Verifica: `dig +short sv360.it` e `dig +short www.sv360.it`.

## 2. Caricare i file sul server
Dal proprio computer, nella cartella del progetto:

    ssh utente@IP_SERVER "sudo mkdir -p /var/www/sv360 && sudo chown $USER /var/www/sv360"
    rsync -avz sv360/ utente@IP_SERVER:/var/www/sv360/ --exclude deploy

## 3. nginx, step 1 (solo HTTP)
    sudo cp sv360/deploy/sv360-stage1-http.conf /etc/nginx/sites-available/sv360
    sudo ln -s /etc/nginx/sites-available/sv360 /etc/nginx/sites-enabled/sv360
    sudo nginx -t && sudo systemctl reload nginx

(Se sul server nginx usa `conf.d/` invece di `sites-available/`, copiare il file lì.)
Aprire http://www.sv360.it: la pagina deve comparire.

## 4. Certificato HTTPS
    sudo apt install -y certbot
    sudo certbot certonly --webroot -w /var/www/sv360 -d sv360.it -d www.sv360.it

## 5. nginx, step 2 (definitivo)
    sudo cp sv360/deploy/sv360-stage2-https.conf /etc/nginx/sites-available/sv360
    sudo nginx -t && sudo systemctl reload nginx

Il rinnovo del certificato è automatico (timer di certbot). Verifica:
`sudo certbot renew --dry-run`.

## 6. Controlli finali
- https://www.sv360.it carica con il lucchetto; http://sv360.it e https://sv360.it
  rimandano a https://www.sv360.it.
- I pulsanti demo e call funzionano da telefono.
- Il video parte e i quattro estratti si fermano dove devono.
- Provare il modulo ambasciatori (oggi apre il programma di posta).
- Firewall Hetzner: aperte le porte 80 e 443.

## Aggiornare la pagina in futuro
Modificare `sv360/index.html` e ripetere solo il comando `rsync` del punto 2.
