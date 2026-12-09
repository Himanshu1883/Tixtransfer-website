from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Normalize API errors into a consistent JSON envelope."""
    response = exception_handler(exc, context)
    if response is None:
        return response

    response.data = {
        'error': {
            'status_code': response.status_code,
            'message': _extract_message(response.data),
            'details': response.data,
        }
    }
    return response


def _extract_message(data):
    if isinstance(data, dict):
        if 'detail' in data:
            return str(data['detail'])
        for value in data.values():
            if isinstance(value, list) and value:
                return str(value[0])
    return 'Request could not be processed.'
