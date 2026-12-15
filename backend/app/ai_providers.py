"""Provider-specific AI HTTP conventions, independent of credential storage."""


class ChatGPTProvider:
    models_url = 'https://api.openai.com/v1/models'
    messages_url = 'https://api.openai.com/v1/responses'

    @staticmethod
    def headers(credential):
        return {'Authorization': 'Bearer ' + credential}

    @staticmethod
    def models(body):
        return [{'id': item['slug'], 'name': item['display_name']}
                for item in body['models'] if item.get('visibility') == 'list']

    @staticmethod
    def generation(model, system, content):
        return {'model': model, 'stream': True, 'store': False, 'max_output_tokens': 1800,
                'input': [{'role': 'system', 'content': system}, {'role': 'user', 'content': content}]}


class ClaudeProvider:
    models_url = 'https://api.anthropic.com/v1/models'
    messages_url = 'https://api.anthropic.com/v1/messages'

    @staticmethod
    def headers(credential):
        return {'x-api-key': credential, 'anthropic-version': '2023-06-01'}

    @staticmethod
    def models(body):
        return [{'id': item['id'], 'name': item['display_name']} for item in body['data']]

    @staticmethod
    def generation(model, system, content):
        return {'model': model, 'max_tokens': 1800, 'system': system,
                'messages': [{'role': 'user', 'content': content}]}


PROVIDERS = {'chatgpt': ChatGPTProvider(), 'claude': ClaudeProvider()}
