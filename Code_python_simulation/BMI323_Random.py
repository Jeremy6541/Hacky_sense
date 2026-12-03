
import tkinter as tk
from tkinter import ttk
import math
import time
from datetime import datetime
import configparser
import influxdb_client_3
import os
import json
import subprocess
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



# La première méthode est la gestion manuelle des fichiers
file = open('config.txt', 'r')
content = file.read()
print(content)
file.close() 



config = configparser.ConfigParser()
config.read("config.txt")

#aller lire dans le txt les information a la connection influxdb3
INFLUX_IP = config["INFLUXDB3_SERVEUR_1"]["host"]
INFLUX_PORT = config["INFLUXDB3_SERVEUR_1"]["port"]
INFLUX_TOKEN = os.getenv(config["INFLUXDB3_SERVEUR_1"]["token"])
INFLUX_DATABASE = config["INFLUXDB3_SERVEUR_1"]["database"]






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
        self.root.after(100, self.actualiser_influx)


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

        
        print("PARTIE TERMINÉE")
        print("Durée :", duree, "secondes")
        print("Nombre de coups :", self.nombre_coups)
     



#PROGRAMME PRINCIPAL
if __name__ == "__main__":

    root = tk.Tk()
    

    application = SimulateurBMI323(root)

    root.mainloop()
