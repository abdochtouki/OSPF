"""
Interface Web pour visualiser et contrôler l'optimisation OSPF
API REST + Dashboard simple
"""

from flask import Flask, jsonify, request, render_template_string
import threading
import os
import sys
from pathlib import Path

# Ajouter le répertoire parent au path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import conditionnel pour éviter les imports circulaires
OptimizationStrategy = None

def _lazy_import():
    global OptimizationStrategy
    if OptimizationStrategy is None:
        from src.cost_calculator import OptimizationStrategy as OS
        OptimizationStrategy = OS

app = Flask(__name__)

# Instance globale de l'optimiseur
optimizer = None
optimization_thread = None

# Template HTML pour le dashboard
DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>OSPF Optimizer Dashboard</title>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;600&display=swap');
        :root {
            --bg: #f7f5f2;
            --card: #ffffff;
            --accent: #f28c28;
            --accent-soft: #f7c27c;
            --text: #111111;
            --muted: #6b6b6b;
            --border: #f1d2ad;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Space Grotesk', sans-serif;
            background: radial-gradient(circle at top left, #ffffff 0%, var(--bg) 55%, #f9efe3 100%);
            color: var(--text);
            min-height: 100vh;
            padding: 24px;
        }
        .container { max-width: 1200px; margin: 0 auto; }
        .header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 20px;
        }
        h1 {
            font-size: 28px;
            letter-spacing: 0.5px;
        }
        .subtitle {
            color: var(--muted);
            font-size: 14px;
        }
        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 16px;
        }
        .card {
            background: var(--card);
            border-radius: 14px;
            padding: 18px;
            border: 1px solid var(--border);
            box-shadow: 0 8px 20px rgba(0, 0, 0, 0.05);
        }
        .card h2 {
            color: var(--text);
            margin-bottom: 12px;
            font-size: 16px;
            border-bottom: 1px solid #f2f2f2;
            padding-bottom: 8px;
        }
        .status-indicator {
            display: inline-block;
            width: 10px;
            height: 10px;
            border-radius: 50%;
            margin-right: 8px;
            border: 2px solid var(--accent);
            background: #ffffff;
        }
        .status-running {
            background: var(--accent);
            animation: pulse 1.6s infinite;
        }
        .status-stopped { background: #ffffff; }
        .status-simulation { background: var(--accent-soft); }
        .metric {
            display: flex;
            justify-content: space-between;
            padding: 10px 0;
            border-bottom: 1px dashed #f0e5d6;
            gap: 12px;
        }
        .metric:last-child { border-bottom: none; }
        .metric-value { font-weight: 600; }
        .controls {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            justify-content: flex-end;
        }
        .btn {
            padding: 10px 16px;
            border-radius: 10px;
            cursor: pointer;
            font-size: 14px;
            border: 1px solid var(--border);
            background: #ffffff;
            color: var(--text);
            transition: transform 0.2s, box-shadow 0.2s, border-color 0.2s;
        }
        .btn:hover { transform: translateY(-1px); box-shadow: 0 6px 14px rgba(0, 0, 0, 0.08); }
        .btn-primary {
            background: var(--accent);
            border-color: var(--accent);
            color: #111111;
        }
        .btn-primary:hover { border-color: #e07a12; }
        .btn-danger {
            border-color: #111111;
        }
        .btn-success {
            border-color: var(--accent);
        }
        .link-table { width: 100%; border-collapse: collapse; margin-top: 12px; }
        .link-table th, .link-table td {
            padding: 12px 10px;
            text-align: left;
            border-bottom: 1px solid #f3ede4;
            font-size: 14px;
        }
        .link-table th { color: var(--muted); font-weight: 600; }
        .progress-bar {
            height: 8px;
            background: #f3ede4;
            border-radius: 6px;
            overflow: hidden;
        }
        .progress-fill {
            height: 100%;
            border-radius: 6px;
            transition: width 0.5s;
            background: var(--accent);
        }
        .progress-low { background: #f7c27c; }
        .progress-medium { background: var(--accent); }
        .progress-high { background: #e07a12; }
        .progress-critical { background: #b95c00; }
        .log-container {
            background: #fffaf2;
            border-radius: 10px;
            padding: 14px;
            max-height: 260px;
            overflow-y: auto;
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
            font-size: 12px;
            border: 1px solid #f3e3cf;
        }
        .log-entry { padding: 4px 0; border-bottom: 1px dashed #f0e5d6; }
        .log-entry:last-child { border-bottom: none; }
        .log-info { color: #111111; }
        .log-warning { color: #e07a12; }
        .log-error { color: #111111; font-weight: 600; }
        .refresh-info { text-align: center; color: var(--muted); font-size: 12px; margin-top: 10px; }
        @keyframes pulse {
            0% { box-shadow: 0 0 0 0 rgba(242, 140, 40, 0.5); }
            70% { box-shadow: 0 0 0 8px rgba(242, 140, 40, 0); }
            100% { box-shadow: 0 0 0 0 rgba(242, 140, 40, 0); }
        }
        @media (max-width: 720px) {
            .header { flex-direction: column; align-items: flex-start; }
            .controls { justify-content: flex-start; }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div>
                <h1>OSPF Optimizer</h1>
                <div class="subtitle">Tableau simple, dynamique, blanc/orange.</div>
            </div>
            <div class="controls">
                <button class="btn btn-primary" onclick="optimizeOnce()">Optimiser Maintenant</button>
                <button class="btn btn-success" onclick="startContinuous()">Démarrer Continu</button>
                <button class="btn btn-danger" onclick="stopOptimizer()">Arrêter</button>
                <button class="btn" onclick="refreshData()">Rafraîchir</button>
            </div>
        </div>
        
        <div class="grid">
            <div class="card">
                <h2>État du Système</h2>
                <div id="status-content">
                    <div class="metric">
                        <span>État</span>
                        <span class="metric-value" id="status-state">Chargement...</span>
                    </div>
                    <div class="metric">
                        <span>Mode</span>
                        <span class="metric-value" id="status-mode">-</span>
                    </div>
                    <div class="metric">
                        <span>Routeurs configurés</span>
                        <span class="metric-value" id="status-routers">-</span>
                    </div>
                    <div class="metric">
                        <span>Liens surveillés</span>
                        <span class="metric-value" id="status-links">-</span>
                    </div>
                    <div class="metric">
                        <span>Optimisations effectuées</span>
                        <span class="metric-value" id="status-count">-</span>
                    </div>
                    <div class="metric">
                        <span>Dernière optimisation</span>
                        <span class="metric-value" id="status-last">-</span>
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>Dernière Optimisation</h2>
                <div id="last-optimization">
                    <p style="color: #6b6b6b;">Aucune optimisation effectuée</p>
                </div>
            </div>
        </div>
        
        <div class="card" style="margin-top: 16px;">
            <h2>État des Liens</h2>
            <table class="link-table">
                <thead>
                    <tr>
                        <th>Lien</th>
                        <th>Utilisation BW</th>
                        <th>Latence</th>
                        <th>Perte</th>
                        <th>Coût Actuel</th>
                        <th>Coût Recommandé</th>
                    </tr>
                </thead>
                <tbody id="links-table-body">
                    <tr><td colspan="6" style="text-align:center; color:#6b6b6b;">Cliquez sur "Optimiser" pour voir les données</td></tr>
                </tbody>
            </table>
        </div>
        
        <div class="card" style="margin-top: 16px;">
            <h2>Logs</h2>
            <div class="log-container" id="logs">
                <div class="log-entry log-info">Dashboard initialisé</div>
            </div>
        </div>
        
        <p class="refresh-info">Auto-refresh toutes les 10 secondes</p>
    </div>
    
    <script>
        function addLog(message, type = 'info') {
            const logs = document.getElementById('logs');
            const entry = document.createElement('div');
            entry.className = `log-entry log-${type}`;
            entry.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
            logs.insertBefore(entry, logs.firstChild);
            if (logs.children.length > 50) logs.removeChild(logs.lastChild);
        }
        
        function getProgressClass(value) {
            if (value < 30) return 'progress-low';
            if (value < 60) return 'progress-medium';
            if (value < 80) return 'progress-high';
            return 'progress-critical';
        }
        
        async function refreshData() {
            try {
                const response = await fetch('/api/status');
                const data = await response.json();
                
                document.getElementById('status-state').innerHTML = 
                    `<span class="status-indicator ${data.running ? 'status-running' : 'status-stopped'}"></span>
                     ${data.running ? 'En cours' : 'Arrêté'}`;
                document.getElementById('status-mode').textContent = 
                    data.simulation_mode ? 'Simulation' : 'Production';
                document.getElementById('status-routers').textContent = 
                    data.configured_routers ? data.configured_routers.length : 0;
                document.getElementById('status-links').textContent = data.monitored_links || 0;
                document.getElementById('status-count').textContent = data.optimization_count || 0;
                document.getElementById('status-last').textContent = 
                    data.last_optimization ? new Date(data.last_optimization).toLocaleString() : 'Jamais';
                    
            } catch (error) {
                addLog('Erreur de connexion au serveur', 'error');
            }
        }
        
        async function optimizeOnce() {
            addLog('Lancement de l\\'optimisation...', 'info');
            try {
                const response = await fetch('/api/optimize', { method: 'POST' });
                const data = await response.json();
                
                if (data.success) {
                    addLog(`Optimisation terminée: ${data.changes_applied} changements`, 'info');
                    updateLinksTable(data.summary);
                    updateLastOptimization(data);
                } else {
                    addLog(`Erreur: ${data.error}`, 'error');
                }
                refreshData();
            } catch (error) {
                addLog('Erreur lors de l\\'optimisation', 'error');
            }
        }
        
        function updateLinksTable(summary) {
            if (!summary || !summary.all_results) return;
            
            const tbody = document.getElementById('links-table-body');
            tbody.innerHTML = '';
            
            summary.all_results.forEach(result => {
                const bw = result.metrics.bandwidth_utilization;
                const row = document.createElement('tr');
                row.innerHTML = `
                    <td>${result.link}</td>
                    <td>
                        <div class="progress-bar">
                            <div class="progress-fill ${getProgressClass(bw)}" style="width: ${bw}%"></div>
                        </div>
                        <small>${bw.toFixed(1)}%</small>
                    </td>
                    <td>${result.metrics.latency_ms.toFixed(1)} ms</td>
                    <td>${result.metrics.packet_loss_percent.toFixed(2)}%</td>
                    <td>${result.current}</td>
                    <td style="color: ${result.will_update ? '#f28c28' : 'inherit'}">${result.calculated}</td>
                `;
                tbody.appendChild(row);
            });
        }
        
        function updateLastOptimization(data) {
            const container = document.getElementById('last-optimization');
            container.innerHTML = `
                <div class="metric">
                    <span>Durée</span>
                    <span class="metric-value">${data.duration_seconds.toFixed(2)}s</span>
                </div>
                <div class="metric">
                    <span>Changements appliqués</span>
                    <span class="metric-value">${data.changes_applied}</span>
                </div>
                <div class="metric">
                    <span>Liens analysés</span>
                    <span class="metric-value">${data.summary.total_links}</span>
                </div>
            `;
        }
        
        async function startContinuous() {
            addLog('Démarrage du mode continu...', 'info');
            try {
                await fetch('/api/start', { method: 'POST' });
                refreshData();
            } catch (error) {
                addLog('Erreur', 'error');
            }
        }
        
        async function stopOptimizer() {
            addLog('Arrêt de l\\'optimiseur...', 'warning');
            try {
                await fetch('/api/stop', { method: 'POST' });
                refreshData();
            } catch (error) {
                addLog('Erreur', 'error');
            }
        }
        
        // Auto-refresh
        setInterval(refreshData, 10000);
        refreshData();
    </script>
</body>
</html>
"""


def init_optimizer(config_path: str = None, simulation: bool = True):
    """Initialise l'optimiseur global"""
    global optimizer
    # Import local pour éviter les imports circulaires
    from ospf_optimizer import OSPFOptimizer
    if config_path is None:
        config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'routers.yaml')
    optimizer = OSPFOptimizer(config_path, simulation_mode=simulation)
    return optimizer


@app.route('/')
def dashboard():
    """Page principale du dashboard"""
    return render_template_string(DASHBOARD_HTML)


@app.route('/api/status')
def get_status():
    """Retourne l'état de l'optimiseur"""
    if optimizer is None:
        return jsonify({'error': 'Optimizer not initialized'}), 500
    return jsonify(optimizer.get_status())


@app.route('/api/optimize', methods=['POST'])
def optimize():
    """Lance une optimisation"""
    if optimizer is None:
        return jsonify({'error': 'Optimizer not initialized'}), 500
    
    _lazy_import()
    
    strategy = request.args.get('strategy', 'composite')
    dry_run = request.args.get('dry_run', 'false').lower() == 'true'
    
    strategy_map = {
        'composite': OptimizationStrategy.COMPOSITE,
        'bandwidth': OptimizationStrategy.BANDWIDTH_BASED,
        'latency': OptimizationStrategy.LATENCY_BASED
    }
    
    result = optimizer.optimize_once(strategy_map.get(strategy, OptimizationStrategy.COMPOSITE), dry_run)
    return jsonify(result)


@app.route('/api/start', methods=['POST'])
def start_continuous():
    """Démarre l'optimisation continue en arrière-plan"""
    global optimization_thread
    
    if optimizer is None:
        return jsonify({'error': 'Optimizer not initialized'}), 500
    
    if optimizer.running:
        return jsonify({'message': 'Already running'})
    
    interval = int(request.args.get('interval', 60))
    
    def run():
        optimizer.run_continuous(interval=interval, dry_run=False)
    
    optimization_thread = threading.Thread(target=run, daemon=True)
    optimization_thread.start()
    
    return jsonify({'message': 'Started', 'interval': interval})


@app.route('/api/stop', methods=['POST'])
def stop_optimizer():
    """Arrête l'optimisation"""
    if optimizer:
        optimizer.stop()
    return jsonify({'message': 'Stopped'})


@app.route('/api/config')
def get_config():
    """Retourne la configuration actuelle"""
    if optimizer is None:
        return jsonify({'error': 'Optimizer not initialized'}), 500
    return jsonify(optimizer.config)


def run_web_server(host: str = '0.0.0.0', port: int = 5000, 
                   config_path: str = None, simulation: bool = True):
    """
    Lance le serveur web
    
    Args:
        host: Adresse d'écoute
        port: Port d'écoute
        config_path: Chemin vers la configuration
        simulation: Mode simulation
    """
    init_optimizer(config_path, simulation)
    print(f"\nDashboard disponible sur http://localhost:{port}\n")
    app.run(host=host, port=port, debug=False)


def create_app(optimizer_instance):
    """
    Crée l'application Flask avec un optimiseur existant
    
    Args:
        optimizer_instance: Instance de OSPFOptimizer déjà configurée
        
    Returns:
        Application Flask configurée
    """
    global optimizer
    optimizer = optimizer_instance
    return app


def run_server(flask_app, host: str = '0.0.0.0', port: int = 5000, debug: bool = False):
    """
    Lance le serveur Flask
    
    Args:
        flask_app: Application Flask
        host: Adresse d'écoute
        port: Port d'écoute  
        debug: Mode debug
    """
    print(f"\nDashboard disponible sur http://localhost:{port}\n")
    flask_app.run(host=host, port=port, debug=debug, use_reloader=False)


if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='OSPF Optimizer Web Interface')
    parser.add_argument('--port', '-p', type=int, default=5000, help='Port du serveur')
    parser.add_argument('--config', '-c', default=None, help='Fichier de configuration')
    parser.add_argument('--simulation', '-s', action='store_true', help='Mode simulation')
    
    args = parser.parse_args()
    
    run_web_server(port=args.port, config_path=args.config, simulation=args.simulation)
