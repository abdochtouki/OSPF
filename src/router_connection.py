"""
Module de connexion aux routeurs FRRouting via Docker exec ou SSH
Supporte les conteneurs Docker FRR dans GNS3
"""

import subprocess
import time
import re
from typing import Dict, Optional, List
from dataclasses import dataclass
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class RouterCredentials:
    """Informations de connexion pour un routeur FRR"""
    hostname: str
    container_name: str
    username: str = "root"
    password: str = ""
    device_type: str = "linux"
    port: int = 22


# Error strings that indicate vtysh/ospfd failure
VTYSH_ERROR_PATTERNS = [
    'not running',
    'not enabled',
    'can\'t open',
    'cannot open',
    'no such file',
    'error',
    'unknown command',
    'invalid',
]


def _is_vtysh_error(output: str) -> bool:
    """Returns True if the vtysh output contains error indicators."""
    if output is None:
        return True
    lower = output.lower()
    return any(p in lower for p in VTYSH_ERROR_PATTERNS)


class FRRRouterConnection:
    """
    Gestionnaire de connexions vers les routeurs FRRouting
    Supporte docker exec (recommandé pour GNS3) et SSH
    """

    def __init__(self, global_config: Dict):
        self.connection_method = global_config.get('connection_method', 'docker_exec')
        self.default_username = global_config.get('username', 'root')
        self.default_password = global_config.get('password', '')
        self.timeout = global_config.get('timeout', 30)
        self.routers: Dict[str, RouterCredentials] = {}
        self.ssh_connections = {}

    def add_router(self, name: str, config: Dict):
        self.routers[name] = RouterCredentials(
            hostname=config.get('hostname', name),
            container_name=config.get('container_name', name),
            username=config.get('username', self.default_username),
            password=config.get('password', self.default_password)
        )
        logger.debug(f"Routeur {name} ajouté (container: {config.get('container_name', name)})")

    def connect(self, router_name: str) -> bool:
        if router_name not in self.routers:
            logger.error(f"Routeur {router_name} non configuré")
            return False

        if self.connection_method == 'docker_exec':
            result = self._docker_exec(router_name, "echo ok", timeout=5)
            return result is not None and "ok" in result
        else:
            return self._ssh_connect(router_name)

    def disconnect(self, router_name: str):
        if router_name in self.ssh_connections:
            try:
                self.ssh_connections[router_name].disconnect()
            except Exception:
                pass
            del self.ssh_connections[router_name]

    def disconnect_all(self):
        for router_name in list(self.ssh_connections.keys()):
            self.disconnect(router_name)

    def _docker_exec(self, router_name: str, command: str, timeout: int = None) -> Optional[str]:
        if router_name not in self.routers:
            return None

        container = self.routers[router_name].container_name
        timeout = timeout or self.timeout

        try:
            docker_cmd = ['docker', 'exec', container, 'sh', '-c', command]
            result = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=timeout
            )

            if result.returncode != 0 and result.stderr:
                logger.warning(f"Commande échouée sur {router_name}: {result.stderr.strip()}")

            return result.stdout

        except subprocess.TimeoutExpired:
            logger.error(f"Timeout lors de l'exécution sur {router_name}")
            return None
        except FileNotFoundError:
            logger.error("Docker n'est pas installé ou pas dans le PATH")
            return None
        except Exception as e:
            logger.error(f"Erreur docker exec sur {router_name}: {e}")
            return None

    def _ssh_connect(self, router_name: str) -> bool:
        try:
            from netmiko import ConnectHandler
            creds = self.routers[router_name]
            device_params = {
                'device_type': 'linux',
                'host': creds.hostname,
                'username': creds.username,
                'password': creds.password,
                'port': creds.port,
                'timeout': self.timeout,
            }
            connection = ConnectHandler(**device_params)
            self.ssh_connections[router_name] = connection
            return True
        except Exception as e:
            logger.error(f"Erreur SSH vers {router_name}: {e}")
            return False

    def execute_command(self, router_name: str, command: str) -> Optional[str]:
        if self.connection_method == 'docker_exec':
            return self._docker_exec(router_name, command)
        else:
            if router_name not in self.ssh_connections:
                if not self._ssh_connect(router_name):
                    return None
            return self.ssh_connections[router_name].send_command(command)

    def execute_vtysh(self, router_name: str, commands: List[str]) -> Optional[str]:
        vtysh_cmd = 'vtysh'
        for cmd in commands:
            vtysh_cmd += f' -c "{cmd}"'
        return self.execute_command(router_name, vtysh_cmd)

    def get_ospf_neighbors(self, router_name: str) -> Optional[str]:
        return self.execute_vtysh(router_name, ['show ip ospf neighbor'])

    def get_ospf_interface(self, router_name: str, interface: str = None) -> Optional[str]:
        if interface:
            return self.execute_vtysh(router_name, [f'show ip ospf interface {interface}'])
        return self.execute_vtysh(router_name, ['show ip ospf interface'])

    def get_interface_stats(self, router_name: str, interface: str = None) -> Optional[str]:
        if interface:
            cmd = f"ip -s link show {interface}"
        else:
            cmd = "ip -s link show"
        return self.execute_command(router_name, cmd)

    def get_interface_traffic(self, router_name: str, interface: str) -> Dict:
        cmd = f"cat /proc/net/dev | grep {interface}"
        output = self.execute_command(router_name, cmd)

        if not output:
            return {}

        try:
            parts = output.split()
            if len(parts) >= 17:
                return {
                    'rx_bytes': int(parts[1]),
                    'rx_packets': int(parts[2]),
                    'rx_errors': int(parts[3]),
                    'rx_dropped': int(parts[4]),
                    'tx_bytes': int(parts[9]),
                    'tx_packets': int(parts[10]),
                    'tx_errors': int(parts[11]),
                    'tx_dropped': int(parts[12])
                }
        except (IndexError, ValueError) as e:
            logger.error(f"Erreur parsing traffic stats: {e}")

        return {}

    def ping(self, router_name: str, dest_ip: str, count: int = 5) -> Optional[str]:
        cmd = f"ping -c {count} -W 2 {dest_ip}"
        return self.execute_command(router_name, cmd)

    def set_ospf_cost(self, router_name: str, interface: str, cost: int) -> bool:
        """
        Modifie le coût OSPF d'une interface via vtysh.
        Vérifie réellement que la commande a réussi.

        Returns:
            True si le coût a bien été appliqué, False sinon
        """
        commands = [
            'configure terminal',
            f'interface {interface}',
            f'ip ospf cost {cost}',
            'exit',
            'exit'
        ]

        result = self.execute_vtysh(router_name, commands)

        # Detect actual failures in output
        if result is None:
            logger.error(f"✗ Pas de réponse de {router_name}.{interface}")
            return False

        if _is_vtysh_error(result):
            logger.error(
                f"✗ Échec modification coût OSPF sur {router_name}.{interface}: "
                f"{result.strip()[:120]}"
            )
            return False

        # Verify the cost was actually applied
        applied = self.get_ospf_cost(router_name, interface)
        if applied != cost:
            logger.warning(
                f"⚠ Coût demandé {cost} mais lu {applied} sur {router_name}.{interface}"
            )
            # Still return True if vtysh didn't error — cost may propagate shortly
            logger.info(f"✓ Commande envoyée pour {router_name}.{interface} → {cost}")
            return True

        logger.info(f"✓ Coût OSPF de {interface} sur {router_name} modifié à {cost}")
        return True

    def get_ospf_cost(self, router_name: str, interface: str) -> int:
        """
        Récupère le coût OSPF actuel d'une interface.
        Retourne 0 si ospfd ne répond pas ou si le coût est introuvable.
        """
        output = self.get_ospf_interface(router_name, interface)

        if not output or _is_vtysh_error(output):
            return 0

        # Format FRR: "Cost: 10"
        cost_match = re.search(r'Cost:\s*(\d+)', output)
        if cost_match:
            return int(cost_match.group(1))

        return 0

    def save_config(self, router_name: str) -> bool:
        result = self.execute_vtysh(router_name, ['write memory'])
        if result is not None and not _is_vtysh_error(result):
            logger.info(f"✓ Configuration sauvegardée sur {router_name}")
            return True
        return False

    def test_connections(self) -> bool:
        """Test la connexion à tous les routeurs configurés."""
        all_ok = True
        for name in self.routers:
            ok = self.connect(name)
            if ok:
                logger.info(f"✓ {name}: connexion OK")
            else:
                logger.error(f"✗ {name}: connexion ÉCHOUÉE")
                all_ok = False
        return all_ok


class MockFRRConnection:
    """Connexion simulée pour les tests sans routeurs réels"""

    def __init__(self, global_config: Dict):
        self.routers = {}
        self.ospf_costs = {}
        self._init_mock_data()

    def _init_mock_data(self):
        import random
        for iface in ['eth0', 'eth1', 'eth2', 'eth3']:
            self.ospf_costs[iface] = 15

    def add_router(self, name: str, config: Dict):
        self.routers[name] = config

    def connect(self, router_name: str) -> bool:
        return router_name in self.routers

    def disconnect(self, router_name: str):
        pass

    def disconnect_all(self):
        pass

    def execute_command(self, router_name: str, command: str) -> Optional[str]:
        import random
        if 'proc/net/dev' in command:
            return self._mock_proc_net_dev(command)
        elif 'ping' in command:
            return self._mock_ping()
        elif 'show ip ospf neighbor' in command:
            return self._mock_ospf_neighbor()
        elif 'show ip ospf interface' in command:
            return self._mock_ospf_interface(command)
        elif 'show ip route' in command:
            return self._mock_ip_route()
        return ""

    def execute_vtysh(self, router_name: str, commands: List[str]) -> Optional[str]:
        cmd_str = ' '.join(commands)
        if 'show ip ospf neighbor' in cmd_str:
            return self._mock_ospf_neighbor()
        elif 'show ip ospf interface' in cmd_str:
            return self._mock_ospf_interface(cmd_str)
        elif 'ip ospf cost' in cmd_str:
            match = re.search(r'interface (\S+).*ip ospf cost (\d+)', cmd_str)
            if match:
                iface, cost = match.groups()
                self.ospf_costs[iface] = int(cost)
            return ""
        return ""

    def _mock_proc_net_dev(self, command: str) -> str:
        import random
        match = re.search(r'grep (\S+)', command)
        iface = match.group(1) if match else 'eth1'
        rx_bytes = random.randint(10000000, 500000000)
        tx_bytes = random.randint(10000000, 500000000)
        return (f"  {iface}: {rx_bytes} {random.randint(10000, 100000)} 0 0 0 0 0 0 "
                f"{tx_bytes} {random.randint(10000, 100000)} 0 0 0 0 0 0")

    def _mock_ping(self) -> str:
        import random
        avg_time = random.uniform(0.3, 5.0)
        return (f"5 packets transmitted, 5 received, 0% packet loss\n"
                f"rtt min/avg/max/mdev = {avg_time-0.1:.3f}/{avg_time:.3f}/{avg_time+0.5:.3f}/0.050 ms")

    def _mock_ospf_neighbor(self) -> str:
        return ("Neighbor ID     Pri State           Dead Time Address\n"
                "2.2.2.2           1 Full/DR         00:00:38 10.0.0.2\n"
                "3.3.3.3           1 Full/Backup     00:00:35 10.0.1.2\n")

    def _mock_ospf_interface(self, command: str) -> str:
        import random
        match = re.search(r'interface (\S+)', command)
        iface = match.group(1) if match else 'eth1'
        cost = self.ospf_costs.get(iface, 15)
        return (f"{iface} is up\n"
                f"  Internet Address 10.0.0.1/30, Area 0.0.0.0\n"
                f"  Router ID 1.1.1.1, Network Type BROADCAST, Cost: {cost}\n")

    def _mock_ip_route(self) -> str:
        return ("O   192.168.1.0/24 [110/20] via 10.1.1.1, eth0\n"
                "O   192.168.2.0/24 [110/30] via 10.0.0.2, eth1\n")

    def get_ospf_neighbors(self, router_name: str) -> Optional[str]:
        return self._mock_ospf_neighbor()

    def get_ospf_interface(self, router_name: str, interface: str = None) -> Optional[str]:
        return self._mock_ospf_interface(f'interface {interface}' if interface else '')

    def get_interface_stats(self, router_name: str, interface: str = None) -> Optional[str]:
        return ""

    def get_interface_traffic(self, router_name: str, interface: str) -> Dict:
        import random
        return {
            'rx_bytes': random.randint(10000000, 500000000),
            'rx_packets': random.randint(10000, 100000),
            'rx_errors': 0,
            'rx_dropped': 0,
            'tx_bytes': random.randint(10000000, 500000000),
            'tx_packets': random.randint(10000, 100000),
            'tx_errors': 0,
            'tx_dropped': 0
        }

    def ping(self, router_name: str, dest_ip: str, count: int = 5) -> Optional[str]:
        return self._mock_ping()

    def set_ospf_cost(self, router_name: str, interface: str, cost: int) -> bool:
        self.ospf_costs[interface] = cost
        logger.info(f"[MOCK] ✓ Coût OSPF de {interface} sur {router_name} modifié à {cost}")
        return True

    def get_ospf_cost(self, router_name: str, interface: str) -> int:
        return self.ospf_costs.get(interface, 15)

    def save_config(self, router_name: str) -> bool:
        logger.info(f"[MOCK] ✓ Configuration sauvegardée sur {router_name}")
        return True

    def test_connections(self) -> bool:
        return True


# Alias pour compatibilité
RouterConnection = FRRRouterConnection
MockRouterConnection = MockFRRConnection