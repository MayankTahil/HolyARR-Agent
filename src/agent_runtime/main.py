import argparse
import json
import os
import subprocess
import threading
from pathlib import Path
from .configure import initialize
from .http import serve
from .turns import lock, pi_command, run_turn


def scheduler_dispatch(root, dreamer, tasks):
    from .goals import operator_token, operator_authorized
    goal_token = operator_token(root)
    def dispatch(path, data):
        if path == '/v1/tasks': return tasks.control(data)
        if path == '/v1/goals': return tasks.goal_control(data)
        if path == '/v1/goals/operator':
            if not operator_authorized(goal_token, data.pop('operator_token', None)):
                raise ValueError('Host operator credential required')
            return tasks.goal_control(data, operator=True)
        if path != '/v1/control': raise ValueError('Unknown endpoint')
        return dreamer.control(data)
    return dispatch


def api_dispatch(root, connections):
    def dispatch(path, data):
        if path == '/v1/provider-config':
            from .provider_settings import configure_provider
            return configure_provider(root, data)
        if path == '/v1/provider-auth':
            return connections.control(data)
        if path == '/v1/notifications':
            from .notifications import control
            return control(root, data)
        if path == '/v1/summary':
            from .summary import summarize
            return summarize(root, data)
        if path != '/v1/chat':
            raise ValueError('Unknown endpoint')
        options = {'memory_project': data['memory_project']} if 'memory_project' in data else {}
        return run_turn(root, data['message'], data.get('session_id', 'default'),
                        response_instructions=data.get('response_instructions', ''), **options)
    return dispatch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['api', 'chat', 'ask', 'memory', 'projection', 'dreamer'])
    parser.add_argument('--session-id', default='default')
    parser.add_argument('--memory-project', help='bind memory tools to this project')
    parser.add_argument('message', nargs='?')
    args = parser.parse_intermixed_args()
    if args.command == 'projection':
        from pi_os_admin.memory import run_worker
        run_worker()
        return
    root, config = initialize('agent' if args.command in ('api', 'chat', 'ask') else args.command)
    if args.command == 'memory':
        from .services import memory_service
        memory_service(root, config)
    elif args.command == 'dreamer':
        from .dreaming import Dreamer
        from .tasks import TaskScheduler
        dreamer = Dreamer(root)
        tasks = TaskScheduler(root)
        dispatch = scheduler_dispatch(root, dreamer, tasks)
        threading.Thread(target=tasks.schedule, daemon=True).start()
        threading.Thread(target=dreamer.schedule, daemon=True).start()
        serve('0.0.0.0', 7432, os.environ['MEMORY_TOKEN'], dispatch).serve_forever()
    elif args.command == 'api':
        from .provider_auth import ProviderConnections
        connections = ProviderConnections(root)
        try:
            serve('0.0.0.0', 8787, os.environ['AGENT_API_TOKEN'], api_dispatch(root, connections),
                  capabilities=['provider_config_v1', 'provider_auth', 'provider_auth_v1',
                                'response_instructions', 'conversation_summary', 'notifications']).serve_forever()
        finally:
            connections.close()
    elif args.command == 'chat':
        os.environ['AGENT_COMPANION_SESSION'] = args.session_id
        if args.memory_project is not None:
            from pi_os_admin.config import project_name
            os.environ['AGENT_MEMORY_PROJECT'] = project_name(args.memory_project)
        with lock(root / 'turn.lock'):
            raise SystemExit(subprocess.call(
                pi_command() + ['--session-dir', str(root / 'sessions'), '--session-id', args.session_id],
                cwd=os.environ.get('AGENT_WORKSPACE', '/workspace')))
    else:
        options = {'memory_project': args.memory_project} if args.memory_project is not None else {}
        print(json.dumps(run_turn(root, args.message, args.session_id, **options)))


if __name__ == '__main__':
    main()
