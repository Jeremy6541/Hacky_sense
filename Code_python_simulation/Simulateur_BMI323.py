
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import math
import time
from datetime import datetime
import configparser
import influxdb_client_3
import os
import json
import subprocess
import threading
import queue
import uuid
import paho.mqtt.client as mqtt
from influxdb_client_3 import InfluxDBClient3

#VARIABLES INFLUXDB3
# accel_x, accel_y, accel_z : Accélérations des 3 axes
# total : Accélération totale
# timestamp : Date et heure de la mesure
# id_partie : Identifiant de la partie

#VARIABLES SQLITE
### stock qui va dans la base influxdb3
## stock qui est dans la base sqlite

# id_partie : Identifiant de la partie
# heure : Heure du coup
# temps_ecoule : Temps écoulé dans la partie
# x, y, z : Accélérations des 3 axes au moment du coup
# total : Accélération totale au moment du coup
# coup_faible : Coup faible
# coup_moyen : Coup moyen
# coup_fort : Coup fort
# coup_amorti : Coup amorti

#VARIABLES PARTIE
# date_debut : Début de la partie
# date_fin : Fin de la partie
# duree : Durée totale de la partie
# nombre_coups : Nombre de coups enregistrés



# Configuration générale
CONFIG_FILE = "config.txt"
config = configparser.ConfigParser()
if not config.read(CONFIG_FILE):
    raise FileNotFoundError(
        "Le fichier config.txt est introuvable. "
        "Il doit contenir la section [INFLUXDB3_SERVEUR_1]."
    )

# Paramètres InfluxDB3 (conservés comme dans le programme original)
INFLUX_IP = config["INFLUXDB3_SERVEUR_1"]["host"]
INFLUX_PORT = config["INFLUXDB3_SERVEUR_1"]["port"]
INFLUX_TOKEN = os.getenv(config["INFLUXDB3_SERVEUR_1"]["token"])
INFLUX_DATABASE = config["INFLUXDB3_SERVEUR_1"]["database"]

# Paramètres MQTT : l'adresse IP sera celle du Raspberry Pi 400.
MQTT_HOST = config.get("MQTT", "host", fallback="192.168.1.100")
MQTT_PORT = config.getint("MQTT", "port", fallback=1883)
MQTT_USERNAME = config.get("MQTT", "username", fallback="")
MQTT_PASSWORD = config.get("MQTT", "password", fallback="")




class SimulateurBMI323:

    def __init__(self, root):

        self.root = root
        self.root.title("Simulateur BMI323")
        self.root.geometry("950x750")
        self.root.minsize(850, 650)

        #VARIABLES
    
        self.partie_active = False
        self.debut_partie = None
        self.temps_ecoule = 0
        self.nombre_coups = 0
        self.id_partie = 0
        self.utilisateur = None
        self.numero_balle = None
        self.record_personnel = 0
        self.date_debut_partie = None
        self.historique_coups = []
        self.client_id = "BMI323-" + uuid.uuid4().hex[:12]
        self.mqtt_queue = queue.Queue()
        self.mqtt_connecte = False
        self.login_en_cours = False
        self.demande_connexion = None

        self.accel_x = tk.DoubleVar(value=0.0)
        self.accel_y = tk.DoubleVar(value=0.0)
        self.accel_z = tk.DoubleVar(value=1.0)

        self.coup_detecte = tk.BooleanVar(value=False)
        self.coup_faible = tk.BooleanVar(value=False)
        self.coup_moyen = tk.BooleanVar(value=False)
        self.coup_fort = tk.BooleanVar(value=False)
        self.coup_amorti = tk.BooleanVar(value=False)

        self.duree_partie = tk.IntVar(value=90)

        #INITIALISATION
        self.configurer_style()
        self.creer_interface()
        self.demarrer_mqtt()
        self.root.after(100, self.actualiser_influx)
        self.root.after(100, self.traiter_messages_mqtt)
        self.root.after(400, self.ouvrir_fenetre_connexion)
        self.root.protocol("WM_DELETE_WINDOW", self.fermer_application)


    #WRITE INFLUX
    def write_Influx(self, accel_x, accel_y, accel_z, accel_total, id_partie):

        tableauListeValeurs = (
            f"hacky,id_partie={id_partie},type_mesure=acceleration "
            f"accel_x={float(accel_x):.3f},"
            f"accel_y={float(accel_y):.3f},"
            f"accel_z={float(accel_z):.3f},"
            f"accel_total={float(accel_total):.3f}"
        )

        commande_write = [
            "influxdb3",
            "write",
            "--host", f"http://{INFLUX_IP}:{INFLUX_PORT}",
            "--database", "banctest",
            "--token", INFLUX_TOKEN,
            tableauListeValeurs
        ]

        subprocess.run(commande_write, check=True)

        #INFLUXDB
    def actualiser_influx(self):

        if self.partie_active:
            x = self.accel_x.get()
            y = self.accel_y.get()
            z = self.accel_z.get()

            total = math.sqrt(x**2 + y**2 + z**2)

            self.write_Influx(x, y, z, total, self.id_partie)

        self.root.after(100, self.actualiser_influx)


    #STYLE
    def configurer_style(self):

        style = ttk.Style()
        style.theme_use("clam")

        fond = "#20242B"
        sections = "#1A1B1D"
        texte = "#FFFFFF"
        accent = "#2196F3"

        self.root.configure(bg=fond)

        style.configure(
            "TFrame",
            background=fond
        )

        style.configure(
            "TLabel",
            background=fond,
            foreground=texte,
            font=("Arial", 10)
        )

        style.configure(
            "TLabelframe",
            background=sections,
            foreground=texte
        )

        style.configure(
            "TLabelframe.Label",
            background=sections,
            foreground=texte,
            font=("Arial", 11, "bold")
        )

        style.configure(
            "TButton",
            background=accent,
            foreground=texte,
            padding=8,
            font=("Arial", 10, "bold")
        )

        style.map(
            "TButton",
            background=[("active", "#7E0303")]
        )

        style.configure(
            "TCheckbutton",
            background=sections,
            foreground=texte
        )

        style.map(
            "TCheckbutton",
            background=[("active", sections)],
            foreground=[("active", accent)]
        )

        style.configure(
            "Horizontal.TScale",
            background=fond
        )

        style.configure(
            "TSpinbox",
            fieldbackground=sections,
            foreground=texte,
            background=sections
        )

        style.configure(
            "Treeview",
            background=sections,
            foreground=texte,
            fieldbackground=sections,
            rowheight=28
        )

        style.configure(
            "Treeview.Heading",
            background=accent,
            foreground=texte,
            font=("Arial", 10, "bold")
        )

    #INTERFACE
    def creer_interface(self):

        titre = ttk.Label(
            self.root,
            text="SIMULATEUR BMI323",
            font=("Arial", 22, "bold")
        )
        titre.pack(pady=15)

        principal = ttk.Frame(self.root, padding=10)
        principal.pack(fill="both", expand=True)

        #ACCELEROMETRE
        cadre_accel = ttk.LabelFrame(
            principal,
            text="Accélérations",
            padding=15
        )
        cadre_accel.pack(fill="x", pady=5) 

        self.creer_slider(cadre_accel, "Axe X", self.accel_x)
        self.creer_slider(cadre_accel, "Axe Y", self.accel_y)
        self.creer_slider(cadre_accel, "Axe Z", self.accel_z)

        self.valeur_totale = ttk.Label(
            cadre_accel,
            text="Accélération totale : 1.00 g",
            font=("Arial", 13, "bold")
        )
        self.valeur_totale.pack(pady=10)

        #IMPACTS
        cadre_impacts = ttk.LabelFrame(
            principal,
            text="Caractéristiques du coup",
            padding=15
        )
        cadre_impacts.pack(fill="x", pady=10)

        ttk.Checkbutton(
            cadre_impacts,
            text="Impact détecté",
            variable=self.coup_detecte
        ).pack(anchor="w", pady=3)

        ttk.Checkbutton(
            cadre_impacts,
            text="Coup faible",
            variable=self.coup_faible
        ).pack(anchor="w", pady=3)

        ttk.Checkbutton(
            cadre_impacts,
            text="Coup moyen",
            variable=self.coup_moyen
        ).pack(anchor="w", pady=3)

        ttk.Checkbutton(
            cadre_impacts,
            text="Coup fort",
            variable=self.coup_fort
        ).pack(anchor="w", pady=3)

        ttk.Checkbutton(
            cadre_impacts,
            text="Coup amorti",
            variable=self.coup_amorti
        ).pack(anchor="w", pady=3)

        #PARTIE
        cadre_partie = ttk.LabelFrame(
            principal,
            text="Gestion de la partie",
            padding=15
        )
        cadre_partie.pack(fill="x", pady=5)

        ligne_duree = ttk.Frame(cadre_partie)
        ligne_duree.pack(fill="x", pady=5)

        ttk.Label(
            ligne_duree,
            text="Durée prévue (secondes) :"
        ).pack(side="left")

        ttk.Spinbox(
            ligne_duree,
            from_=10,
            to=3600,
            increment=10,
            textvariable=self.duree_partie,
            width=10
        ).pack(side="left", padx=10)

        #INFORMATIONS PARTIE
        infos = ttk.Frame(cadre_partie)
        infos.pack(fill="x", pady=10)

        self.label_temps = ttk.Label(
            infos,
            text="Temps : 00:00",
            font=("Arial", 14, "bold")
        )
        self.label_temps.pack(side="left", padx=20)

        self.label_coups = ttk.Label(
            infos,
            text="Nombre de coups : 0",
            font=("Arial", 14, "bold")
        )
        self.label_coups.pack(side="left", padx=20)

        #BOUTONS
        boutons = ttk.Frame(cadre_partie)
        boutons.pack(fill="x", pady=10)

        ttk.Button(
            boutons,
            text="Démarrer la partie",
            command=self.demarrer_partie
        ).pack(side="left", padx=5)

        ttk.Button(
            boutons,
            text="Enregistrer le coup",
            command=self.enregistrer_coup
        ).pack(side="left", padx=5)

        ttk.Button(
            boutons,
            text="Terminer la partie",
            command=self.terminer_partie
        ).pack(side="left", padx=5)

        #HISTORIQUE
        cadre_historique = ttk.LabelFrame(
            principal,
            text="Historique des coups",
            padding=10
        )
        cadre_historique.pack(fill="both", expand=True, pady=10)

        colonnes = (
            "heure",
            "x",
            "y",
            "z",
            "total",
            "faible",
            "moyen",
            "fort",
            "amorti"
        )

        self.tableau = ttk.Treeview(
            cadre_historique,
            columns=colonnes,
            show="headings",
            height=10
        )

        titres = {
            "heure": "Heure",
            "x": "X (g)",
            "y": "Y (g)",
            "z": "Z (g)",
            "total": "Total (g)",
            "faible": "Faible",
            "moyen": "Moyen",
            "fort": "Fort",
            "amorti": "Amorti"
        }

        for colonne in colonnes:

            self.tableau.heading(
                colonne,
                text=titres[colonne]
            )

            self.tableau.column(
                colonne,
                width=85,
                anchor="center"
            )

        self.tableau.pack(fill="both", expand=True)

        #CONNEXIONS
        self.label_connexion = ttk.Label(
            principal,
            text="SQLite : Non connecté | InfluxDB3 : Non connecté",
            foreground="gray"
        )
        self.label_connexion.pack(pady=5)

        self.label_session = ttk.Label(
            principal,
            text="Utilisateur : non connecté | Balle : aucune | Record : 0",
            font=("Arial", 10, "bold")
        )
        self.label_session.pack(pady=3)

    #SLIDERS
    def creer_slider(self, parent, nom, variable):

        ligne = ttk.Frame(parent)
        ligne.pack(fill="x", pady=5)

        ttk.Label(
            ligne,
            text=nom,
            width=10
        ).pack(side="left")

        slider = ttk.Scale(
            ligne,
            from_=-16,
            to=16,
            variable=variable,
            command=lambda valeur: self.actualiser_acceleration()
        )

        slider.pack(
            side="left",
            fill="x",
            expand=True,
            padx=10
        )

        valeur = ttk.Label(
            ligne,
            text="0.00 g",
            width=10
        )
        valeur.pack(side="right")

        if nom == "Axe X":
            self.label_x = valeur
        elif nom == "Axe Y":
            self.label_y = valeur
        else:
            self.label_z = valeur

    #ACCELERATIONS
    def actualiser_acceleration(self):

        x = self.accel_x.get()
        y = self.accel_y.get()
        z = self.accel_z.get()

        total = math.sqrt(x**2 + y**2 + z**2)

        self.label_x.config(text=f"{x:.2f} g")
        self.label_y.config(text=f"{y:.2f} g")
        self.label_z.config(text=f"{z:.2f} g")

        self.valeur_totale.config(
            text=f"Accélération totale : {total:.2f} g"
        )

    #DEMARRAGE PARTIE
    def demarrer_partie(self):

        if self.partie_active:
            return
        
        self.id_partie += 1
        self.partie_active = True
        self.debut_partie = time.time()
        self.nombre_coups = 0

        self.tableau.delete(*self.tableau.get_children())

        self.actualiser_compteur()
        self.actualiser_temps()

        print("Nouvelle partie démarrée")

    #CHRONOMETRE
    def actualiser_temps(self):

        if not self.partie_active:
            return

        self.temps_ecoule = int(time.time() - self.debut_partie)

        minutes = self.temps_ecoule // 60
        secondes = self.temps_ecoule % 60

        self.label_temps.config(
            text=f"Temps : {minutes:02d}:{secondes:02d}"
        )

        if self.temps_ecoule >= self.duree_partie.get():
            self.terminer_partie()
            return

        self.root.after(1000, self.actualiser_temps)

    #COMPTEUR
    def actualiser_compteur(self):

        self.label_coups.config(
            text=f"Nombre de coups : {self.nombre_coups}"
        )

    #ENREGISTREMENT COUPS
    def enregistrer_coup(self):

        if not self.partie_active:
            print("Aucune partie active")
            return

        if not self.coup_detecte.get():
            print("Aucun impact détecté")
            return

        x = self.accel_x.get()
        y = self.accel_y.get()
        z = self.accel_z.get()

        total = math.sqrt(x**2 + y**2 + z**2)

        heure = datetime.now().strftime("%H:%M:%S")

        faible = "Oui" if self.coup_faible.get() else "Non"
        moyen = "Oui" if self.coup_moyen.get() else "Non"
        fort = "Oui" if self.coup_fort.get() else "Non"
        amorti = "Oui" if self.coup_amorti.get() else "Non"

        self.nombre_coups += 1

        self.historique_coups.append({
            "time": datetime.now().isoformat(timespec="seconds"),
            "elapsed_seconds": int(time.time() - self.debut_partie),
            "x": float(x),
            "y": float(y),
            "z": float(z),
            "total": float(total),
            "weak": bool(self.coup_faible.get()),
            "medium": bool(self.coup_moyen.get()),
            "strong": bool(self.coup_fort.get()),
            "damped": bool(self.coup_amorti.get())
        })

        self.tableau.insert(
            "",
            "end",
            values=(
                heure,
                f"{x:.2f}",
                f"{y:.2f}",
                f"{z:.2f}",
                f"{total:.2f}",
                faible,
                moyen,
                fort,
                amorti
            )
        )

        self.actualiser_compteur()

        print("Coup enregistré :", self.nombre_coups)


    # MQTT : le simulateur ne se connecte jamais directement à SQLite.
    # Il envoie des messages JSON au service bmi323_mqtt_server.py du Raspberry Pi.
    def demarrer_mqtt(self):
        try:
            self.client_mqtt = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id=self.client_id
            )
            if MQTT_USERNAME:
                self.client_mqtt.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)

            self.client_mqtt.on_connect = self.mqtt_on_connect
            self.client_mqtt.on_disconnect = self.mqtt_on_disconnect
            self.client_mqtt.on_message = self.mqtt_on_message
            self.client_mqtt.reconnect_delay_set(min_delay=1, max_delay=30)
            self.client_mqtt.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
            self.client_mqtt.loop_start()
            self.label_connexion.config(
                text=f"MQTT : connexion à {MQTT_HOST}:{MQTT_PORT} | InfluxDB3 : configuré"
            )
        except Exception as exc:
            self.mqtt_connecte = False
            messagebox.showerror("Erreur MQTT", f"Impossible de démarrer le client MQTT :\n{exc}")

    def mqtt_on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(f"bmi323/responses/{self.client_id}", qos=1)
            self.mqtt_queue.put({"_event": "connected"})
        else:
            self.mqtt_queue.put({"_event": "connection_error", "error": str(reason_code)})

    def mqtt_on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.mqtt_queue.put({"_event": "disconnected", "error": str(reason_code)})

    def mqtt_on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            self.mqtt_queue.put(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.mqtt_queue.put({"_event": "invalid_message", "error": str(exc)})

    def envoyer_requete(self, donnees):
        if not self.mqtt_connecte:
            messagebox.showerror("MQTT indisponible", "Aucune connexion au serveur MQTT.")
            return None

        request_id = str(uuid.uuid4())
        message = dict(donnees)
        message.update({
            "client_id": self.client_id,
            "request_id": request_id
        })
        try:
            resultat = self.client_mqtt.publish(
                "bmi323/requests",
                json.dumps(message, ensure_ascii=False),
                qos=1
            )
            if resultat.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"Erreur de publication MQTT : {resultat.rc}")
            return request_id
        except Exception as exc:
            messagebox.showerror("Erreur MQTT", str(exc))
            return None

    def traiter_messages_mqtt(self):
        try:
            while True:
                message = self.mqtt_queue.get_nowait()
                evenement = message.get("_event")

                if evenement == "connected":
                    self.mqtt_connecte = True
                    self.label_connexion.config(
                        text=f"MQTT : connecté ({MQTT_HOST}) | InfluxDB3 : configuré"
                    )
                    continue
                if evenement in ("disconnected", "connection_error"):
                    self.mqtt_connecte = False
                    self.label_connexion.config(
                        text="MQTT : déconnecté | InfluxDB3 : configuré"
                    )
                    continue
                if evenement == "invalid_message":
                    print("Message MQTT invalide :", message.get("error"))
                    continue

                self.traiter_reponse_serveur(message)
        except queue.Empty:
            pass

        self.root.after(100, self.traiter_messages_mqtt)

    def traiter_reponse_serveur(self, reponse):
        action = reponse.get("action")
        ok = reponse.get("ok", False)

        if action == "login":
            if ok:
                self.utilisateur = reponse.get("user", self.utilisateur)
                self.numero_balle = reponse.get("ball_number", self.numero_balle)
                self.record_personnel = int(reponse.get("best_hit_count", 0))
                self.label_session.config(
                    text=f"Utilisateur : {self.utilisateur} | Balle : {self.numero_balle} | Record : {self.record_personnel} coups"
                )
                self.login_en_cours = False
                if self.login_window and self.login_window.winfo_exists():
                    self.login_window.destroy()
                messagebox.showinfo(
                    "Connexion réussie",
                    f"Bienvenue {self.utilisateur} !\nRecord personnel : {self.record_personnel} coups."
                )
            elif reponse.get("error") == "ball_not_found":
                self.demander_enregistrement_balle()
            else:
                self.login_en_cours = False
                messagebox.showerror("Connexion refusée", f"Le serveur a refusé la connexion : {reponse.get('error', 'erreur inconnue')}")

        elif action == "register_ball":
            if ok:
                messagebox.showinfo("Balle enregistrée", "La balle a été ajoutée à la base centrale.")
                self.envoyer_requete({
                    "action": "login",
                    "user": self.utilisateur_saisi,
                    "ball_number": self.balle_saisie
                })
            else:
                messagebox.showerror("Enregistrement impossible", f"Le serveur n'a pas enregistré la balle : {reponse.get('error', 'erreur inconnue')}")

        elif action == "finish_game":
            if ok:
                self.record_personnel = int(reponse.get("best_hit_count", self.record_personnel))
                self.label_session.config(
                    text=f"Utilisateur : {self.utilisateur} | Balle : {self.numero_balle} | Record : {self.record_personnel} coups"
                )
                if reponse.get("new_record"):
                    messagebox.showinfo("Nouveau record !", f"Nouveau record personnel : {self.record_personnel} coups.")
                else:
                    messagebox.showinfo("Partie enregistrée", f"Partie sauvegardée.\nRecord personnel : {self.record_personnel} coups.")
            else:
                messagebox.showerror("Sauvegarde échouée", f"La partie n'a pas été enregistrée : {reponse.get('error', 'erreur inconnue')}")

    def ouvrir_fenetre_connexion(self):
        self.login_window = tk.Toplevel(self.root)
        self.login_window.title("Connexion au simulateur BMI323")
        self.login_window.geometry("380x230")
        self.login_window.resizable(False, False)
        self.login_window.transient(self.root)
        self.login_window.grab_set()

        cadre = ttk.Frame(self.login_window, padding=18)
        cadre.pack(fill="both", expand=True)

        ttk.Label(cadre, text="Connexion au simulateur", font=("Arial", 15, "bold")).pack(pady=(0, 12))
        ttk.Label(cadre, text="Utilisateur").pack(anchor="w")
        self.champ_utilisateur = ttk.Entry(cadre, width=35)
        self.champ_utilisateur.pack(fill="x", pady=(2, 8))
        ttk.Label(cadre, text="Numéro de la balle").pack(anchor="w")
        self.champ_balle = ttk.Entry(cadre, width=35)
        self.champ_balle.pack(fill="x", pady=(2, 12))

        self.bouton_connexion = ttk.Button(cadre, text="Se connecter", command=self.demander_connexion)
        self.bouton_connexion.pack()
        self.login_window.protocol("WM_DELETE_WINDOW", self.fermer_fenetre_connexion)
        self.champ_utilisateur.focus_set()

    def fermer_fenetre_connexion(self):
        if not self.utilisateur:
            if messagebox.askyesno("Quitter", "Aucun utilisateur n'est connecté. Quitter le simulateur ?"):
                self.fermer_application()
        else:
            self.login_window.destroy()

    def demander_connexion(self):
        utilisateur = self.champ_utilisateur.get().strip()
        balle = self.champ_balle.get().strip()
        if not utilisateur or not balle:
            messagebox.showwarning("Informations manquantes", "Saisis un utilisateur et un numéro de balle.")
            return
        if not self.mqtt_connecte:
            messagebox.showerror("Serveur indisponible", "Le serveur MQTT n'est pas encore connecté.")
            return

        self.utilisateur_saisi = utilisateur
        self.balle_saisie = balle
        self.login_en_cours = True
        self.bouton_connexion.config(state="disabled")
        self.envoyer_requete({
            "action": "login",
            "user": utilisateur,
            "ball_number": balle
        })

    def demander_enregistrement_balle(self):
        date_fabrication = simpledialog.askstring(
            "Nouvelle balle",
            "Cette balle n'est pas enregistrée.\nDate de fabrication (AAAA-MM-JJ) :",
            parent=self.login_window
        )
        if not date_fabrication:
            self.login_en_cours = False
            self.bouton_connexion.config(state="normal")
            return
        self.envoyer_requete({
            "action": "register_ball",
            "ball_number": self.balle_saisie,
            "manufacture_date": date_fabrication.strip()
        })

    def fermer_application(self):
        try:
            if self.partie_active:
                if not messagebox.askyesno("Quitter", "Une partie est en cours. La terminer avant de quitter ?"):
                    return
                self.terminer_partie()
            if hasattr(self, "client_mqtt"):
                self.client_mqtt.loop_stop()
                self.client_mqtt.disconnect()
        except Exception as exc:
            print("Erreur à la fermeture :", exc)
        self.root.destroy()

    #FIN PARTIE
    def terminer_partie(self):

        if not self.partie_active:
            return

        self.partie_active = False

        duree = int(time.time() - self.debut_partie)

        minutes = duree // 60
        secondes = duree % 60

        self.label_temps.config(
            text=f"Temps : {minutes:02d}:{secondes:02d}"
        )

        
        date_fin = datetime.now().isoformat(timespec="seconds")
        print("PARTIE TERMINÉE")
        print("Durée :", duree, "secondes")
        print("Nombre de coups :", self.nombre_coups)

        if self.utilisateur and self.numero_balle and self.mqtt_connecte:
            self.envoyer_requete({
                "action": "finish_game",
                "user": self.utilisateur,
                "ball_number": self.numero_balle,
                "game_id": str(uuid.uuid4()),
                "started_at": self.date_debut_partie,
                "ended_at": date_fin,
                "duration_seconds": duree,
                "hit_count": self.nombre_coups,
                "hits": self.historique_coups
            })
        elif self.utilisateur and self.numero_balle:
            messagebox.showwarning(
                "Résultat non transmis",
                "La partie est terminée, mais le serveur MQTT est indisponible. "
                "Le résultat n'a pas été envoyé à SQLite."
            )
     



#PROGRAMME PRINCIPAL
if __name__ == "__main__":

    root = tk.Tk()
    

    application = SimulateurBMI323(root)

    root.mainloop()
