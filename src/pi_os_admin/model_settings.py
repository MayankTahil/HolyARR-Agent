"""Explicit provider settings survive router aliases and the loopback worker broker."""
def auxiliary_body(model):
    if 'auxiliary_extra_body' in model:
        return dict(model['auxiliary_extra_body'])
    # Retain the qualified managed-vLLM behavior for existing installations.
    if model['id'].startswith('Qwen/Qwen3.8'):
        return {'chat_template_kwargs': {'enable_thinking': False}}
    return {}


def thinking_modes(model):
    """Only advertise off when the configured transport can actually disable it."""
    compat = model.get('pi_compat') or {}
    template = compat.get('chatTemplateKwargs', {})
    known = not compat and model['id'].startswith('Qwen/Qwen3.8')
    explicit = compat.get('thinkingFormat') in ('qwen', 'qwen-chat-template') or (
        compat.get('thinkingFormat') == 'chat-template' and
        template.get('enable_thinking') == {'$var': 'thinking.enabled'})
    return (['off'] if known or explicit else []) + ['low', 'medium']


def default_thinking(model, config):
    modes = thinking_modes(model)
    selected = config.get('workspace', {}).get('default_thinking', modes[0])
    if selected not in modes:
        raise ValueError('The configured default reasoning mode is unsupported by this provider')
    return selected


def pi_model(model, thinking=None):
    result = {'id': model['id'], 'reasoning': True, 'input': ['text'],
              'contextWindow': model['context_window'], 'maxTokens': model['max_tokens']}
    if 'pi_compat' in model:
        result['compat'] = dict(model['pi_compat'])
    elif thinking == 'off' and model['id'].startswith('Qwen/Qwen3.8'):
        # The loopback URL hides the real backend from Pi's provider detection.
        # Low/medium keep their existing reasoning_effort transport unchanged.
        result['compat'] = {'thinkingFormat': 'qwen-chat-template'}
    return result


def output_budget(model, limit):
    field = model.get('pi_compat', {}).get('maxTokensField', 'max_tokens')
    return {field: min(limit, model['max_tokens'])}
