"""Return an untouched internal requisition editor to its source application."""
import re
from wxs_final import fingerprint
from wxs_route_notice import inspect_notices


def preview_close(session, runtime, title, body, attachments):
    session.check_window()
    state = session.status()
    if (session.frame_errors or not session.window.get('enabled', True)
            or state.get('app_type') != 'sancgian' or state.get('processed') is not False
            or state.get('edit_mode') != 2 or state.get('is_modified') is not False
            or state.get('recipient') != '내부결재' or state.get('auto_send')
            or state.get('task_card') != '과제카드'
            or not title.strip() or state.get('title') != title or state.get('hwp_title') != title
            or not body.strip() or (state.get('body') or '').splitlines() != body.splitlines()
            or len(state.get('approval_rows', [])) != 1
            or not re.match(r'^\s*1\s*기안', state['approval_rows'][0])
            or inspect_notices(session.window, runtime)['notices']):
        raise ValueError('Expected the original untouched internal draft with just its drafter')
    files = state.get('attachments', [])
    if (not attachments or len(files) != len(attachments) or len(set(attachments)) != len(files)
            or not all(name and name in [str(cell).strip() for cell in entry['cells']]
                       for name, entry in zip(attachments, files))):
        raise ValueError('Expected the same ordered attachment filenames')
    return {'fingerprint': fingerprint({'window': session.window, 'state': state}),
            'title': title, 'attachments': attachments, 'applied': False, 'submission': 'not_attempted'}
