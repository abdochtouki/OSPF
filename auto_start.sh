#!/usr/bin/env python3
"""
Script de démarrage automatique de l'OSPF Optimizer
Détecte automatiquement les noms des conteneurs GNS3 et met à jour la configuration
Initialise automatiquement ospfd dans les conteneurs FRR
"""

import subprocess
import re
import sys
import os
import time
import yaml
import argparse
from pathlib import Path


def get_docker_containers():
    """
    Récupère la liste des conteneurs Docker en cours d'exécution

    Returns:
        dict: Dictionnaire {nom_routeur: nom_conteneur_complet}
    """
    try:
        result = subprocess.run(
            ['docker', 'ps', '--format', '{{.Names}}\t{{.Image}}'],
            capture_output=True,
            text=True,
            timeout=10
        )

        if result.returncode != 0:
            print(f"Erreur lors de l'exécution de docker ps: {result.stderr}")
            return {}

        containers = {}
        lines = result.stdout.strip().split('\n')

        router_patterns = ['ABR1', 'ABR2', 'ABR3', 'R1', 'R2', 'R3', 'R4']
        pc_patterns = ['PC1', 'PC2', 'PC3', 'PC4']

        for line in lines:
            if not line.strip():
                continue

            parts = line.split('\t')
            if len(parts) < 2:
                continue

            container_name = parts[0]
            image_name = parts[1]

            for router in router_patterns:
                if f'.{router}.' in container_name or f'-{router}-' in container_name or container_name.endswith(f'.{router}'):
                    if 'frr' in image_name.lower() or 'frrouting' in image_name.lower():
                        containers[router] = container_name
                        break

            for pc in pc_patterns:
                if f'.{pc}.' in container_name or f'-{pc}-' in container_name or container_name.endswith(f'.{pc}'):
                    if 'alpine' in image_name.lower():
                        containers[pc] = container_name
                        break

        return containers

    except subprocess.TimeoutExpired:
        print("Timeout lors de l'exécution de docker ps")
        return {}
    except FileNotFoundError:
        print("Docker n'est pas installé ou pas dans le PATH")
        return {}
    except Exception as e:
        print(f"Erreur: {e}")
        return {}


def setup_frr_containers(containers, verbose=False):
    """
    Initialise ospfd dans tous les conteneurs FRR :
      - Active ospfd dans /etc/frr/daemons
      - Crée /etc/frr/vtysh.conf si absent
      - Démarre ospfd s'il ne tourne pas
      - Charge frr.conf dans les daemons via vtysh -b

    Args:
        containers: dict {nom_routeur: nom_conteneur}
        verbose: afficher les détails
    """
    frr_routers = ['ABR1', 'ABR2', 'ABR3', 'R1', 'R2', 'R3', 'R4']

    print("\nInitialisation des daemons FRR...")

    for router in frr_routers:
        if router not in containers:
            print(f"  [{router}] Non trouvé, ignoré")
            continue

        container = containers[router]

        # 1. Activer ospfd dans /etc/frr/daemons
        subprocess.run(
            ['docker', 'exec', container,
             'sed', '-i', 's/ospfd=no/ospfd=yes/', '/etc/frr/daemons'],
            capture_output=not verbose
        )

        # 2. Créer vtysh.conf s'il n'existe pas
        subprocess.run(
            ['docker', 'exec', container,
             'sh', '-c',
             'touch /etc/frr/vtysh.conf && chown frr:frr /etc/frr/vtysh.conf'],
            capture_output=not verbose
        )

        # 3. Vérifier si ospfd tourne déjà
        check = subprocess.run(
            ['docker', 'exec', container, 'pgrep', '-x', 'ospfd'],
            capture_output=True
        )

        if check.returncode != 0:
            # ospfd ne tourne pas → le démarrer
            subprocess.run(
                ['docker', 'exec', container,
                 '/usr/lib/frr/ospfd', '-d', '-F', 'traditional', '-A', '127.0.0.1'],
                capture_output=not verbose
            )
            if verbose:
                print(f"  [{router}] ospfd démarré")
        else:
            if verbose:
                print(f"  [{router}] ospfd déjà en cours d'exécution")

        # 4. Charger frr.conf dans les daemons
        load = subprocess.run(
            ['docker', 'exec', container, 'vtysh', '-b'],
            capture_output=True,
            text=True
        )

        if load.returncode == 0:
            print(f"  [{router}] ✓ Configuration OSPF chargée")
        else:
            # vtysh -b peut retourner des warnings non bloquants
            if 'ospf' in load.stderr.lower() and 'not running' in load.stderr.lower():
                print(f"  [{router}] ✗ ospfd n'a pas démarré correctement")
                if verbose:
                    print(f"         {load.stderr.strip()}")
            else:
                print(f"  [{router}] ✓ Configuration chargée (avec warnings mineurs)")

    # Attendre que les adjacences OSPF se forment
    print("\nAttente de la convergence OSPF (30s)...")
    time.sleep(30)

    # Vérifier les voisins sur ABR1
    if 'ABR1' in containers:
        result = subprocess.run(
            ['docker', 'exec', containers['ABR1'],
             'vtysh', '-c', 'show ip ospf neighbor'],
            capture_output=True, text=True
        )
        if 'Full' in result.stdout:
            print("✓ Adjacences OSPF établies (état Full détecté)")
        else:
            print("⚠ Adjacences OSPF pas encore en état Full - vérifiez manuellement")
            if verbose and result.stdout:
                print(result.stdout)


def update_routers_yaml(config_path: str, containers: dict) -> bool:
    """
    Met à jour le fichier routers.yaml en préservant le format.
    VERSION CORRIGÉE : gère correctement les guillemets sans les dupliquer.

    Args:
        config_path: Chemin vers le fichier de configuration
        containers: Dictionnaire des conteneurs détectés

    Returns:
        bool: True si la mise à jour a réussi
    """
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            content = f.read()

        updated = False
        updates = []

        for router_name, new_container_name in containers.items():
            # Correspondre à container_name avec ou sans guillemets, avec ou sans quote finale parasite
            # Exemples gérés :
            #   container_name: GNS3.ABR1.uuid"
            #   container_name: "GNS3.ABR1.uuid"
            #   container_name: GNS3.ABR1.uuid
            pattern = (
                r'(container_name:\s*)'          # clé
                r'["\']?'                         # guillemet ouvrant optionnel
                r'(GNS3\.' + re.escape(router_name) + r'\.[a-f0-9-]+)'  # valeur
                r'["\']?'                         # guillemet fermant optionnel (peut être parasite)
                r'(\s*(?:\n|$))'                  # fin de ligne
            )

            match = re.search(pattern, content)
            if match:
                old_value = match.group(2)
                if old_value != new_container_name:
                    # Toujours écrire avec guillemets propres
                    replacement = rf'\g<1>"{new_container_name}"\g<3>'
                    content = re.sub(pattern, replacement, content)
                    updates.append(f"  {router_name}: {old_value} → {new_container_name}")
                    updated = True
                else:
                    # Même valeur mais vérifier que les guillemets sont propres
                    full_match = match.group(0)
                    # Reconstruire proprement si mal formaté
                    proper = f'{match.group(1)}"{new_container_name}"{match.group(3)}'
                    if full_match != proper:
                        content = content.replace(full_match, proper, 1)
                        updated = True

        if updated:
            with open(config_path, 'w', encoding='utf-8') as f:
                f.write(content)
            if updates:
                print("\nConfiguration mise à jour:")
                for u in updates:
                    print(f"  {u}")
            else:
                print("\nConfiguration nettoyée (guillemets corrigés)")
        else:
            print("\nConfiguration déjà à jour (aucune modification nécessaire)")

        return True

    except Exception as e:
        print(f"Erreur lors de la mise à jour: {e}")
        return False


def start_optimizer(config_path: str, args):
    """
    Lance l'optimiseur OSPF

    Args:
        config_path: Chemin vers le fichier de configuration
        args: Arguments de la ligne de commande
    """
    cmd = [sys.executable, 'ospf_optimizer.py', '--config', config_path]

    if args.web:
        cmd.extend(['--web', '--port', str(args.port)])
    if args.dry_run:
        cmd.append('--dry-run')
    if args.verbose:
        cmd.append('--verbose')
    if args.simulation:
        cmd.append('--simulation')
    if args.once:
        cmd.append('--once')
    if args.interval:
        cmd.extend(['--interval', str(args.interval)])
    if args.strategy:
        cmd.extend(['--strategy', args.strategy])

    print(f"\nDémarrage de l'optimiseur: {' '.join(cmd)}\n")
    print("=" * 60)

    try:
        os.execvp(sys.executable, cmd)
    except Exception as e:
        print(f"Erreur lors du démarrage: {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description='Démarrage automatique de l\'OSPF Optimizer',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples:
  python auto_start.py                     # Démarrage standard
  python auto_start.py --web               # Avec dashboard web
  python auto_start.py --dry-run --verbose # Mode test détaillé
  python auto_start.py --detect-only       # Détection sans démarrage
  python auto_start.py --no-frr-setup      # Sauter l'init FRR
        """
    )

    parser.add_argument('--config', '-c', default='config/routers.yaml')
    parser.add_argument('--detect-only', '-d', action='store_true',
                        help='Détecte et met à jour sans démarrer')
    parser.add_argument('--no-update', action='store_true',
                        help='Ne pas mettre à jour la configuration')
    parser.add_argument('--no-frr-setup', action='store_true',
                        help='Sauter l\'initialisation FRR (ospfd, vtysh.conf)')
    parser.add_argument('--web', '-w', action='store_true')
    parser.add_argument('--port', '-p', type=int, default=8080)
    parser.add_argument('--simulation', '-s', action='store_true')
    parser.add_argument('--dry-run', '-n', action='store_true')
    parser.add_argument('--verbose', '-v', action='store_true')
    parser.add_argument('--once', '-1', action='store_true')
    parser.add_argument('--interval', '-i', type=int, default=None)
    parser.add_argument('--strategy',
                        choices=['composite', 'bandwidth', 'latency'],
                        default=None)

    args = parser.parse_args()

    script_dir = Path(__file__).parent
    os.chdir(script_dir)

    print("=" * 60)
    print("OSPF Optimizer - Démarrage Automatique")
    print("=" * 60)

    # Étape 1 : Détecter les conteneurs
    print("\nDétection des conteneurs Docker GNS3...")
    containers = get_docker_containers()

    if not containers:
        print("\nAucun conteneur FRR détecté!")
        print("   Vérifiez que:")
        print("   1. GNS3 est lancé avec un projet ouvert")
        print("   2. Les routeurs sont démarrés")
        print("   3. Docker est accessible (docker ps)")

        if not args.simulation:
            response = input("\n   Continuer quand même? (o/N): ")
            if response.lower() != 'o':
                sys.exit(1)
    else:
        print(f"\n{len(containers)} conteneurs détectés:")
        for name, container in sorted(containers.items()):
            print(f"   {name}: {container}")

    # Étape 2 : Mettre à jour la configuration
    if not args.no_update and containers:
        print(f"\nMise à jour de {args.config}...")
        update_routers_yaml(args.config, containers)

    # Étape 3 : Initialiser FRR (ospfd + vtysh.conf + config)
    if not args.no_frr_setup and not args.simulation and containers:
        setup_frr_containers(containers, verbose=args.verbose)

    # Étape 4 : Démarrer l'optimiseur
    if args.detect_only:
        print("\nDétection terminée (--detect-only)")
        sys.exit(0)

    start_optimizer(args.config, args)


if __name__ == '__main__':
    main()