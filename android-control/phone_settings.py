"""Small allowlist of phone settings. Reading never changes the device."""
import re
import core

FIELDS = {
    'adaptive_brightness': ('system','screen_brightness_mode'),
    'brightness': ('system','screen_brightness'),
    'screen_timeout': ('system','screen_off_timeout'),
    'fast_charging': ('system','adaptive_fast_charging'),
    'super_fast_charging': ('system','super_fast_charging'),
    'enhanced_processing': ('global','enhanced_processing'),
    'vibrate_when_ringing': ('system','vibrate_when_ringing'),
}
BOOLEAN = set(FIELDS) - {'brightness','screen_timeout'}
TIMEOUTS = (15000,30000,60000,120000,300000,600000)


def volume(serial, stream):
    raw = core.shell(serial,'cmd','media_session','volume','--stream',stream,'--get').decode(errors='replace')
    m = re.search(r'volume is (\d+) in range \[(\d+)\.\.(\d+)\]',raw)
    return {'value':int(m[1]),'min':int(m[2]),'max':int(m[3])} if m else None


def read(serial):
    commands='\n'.join(f'settings get {namespace} {key}' for namespace,key in FIELDS.values())
    values=core.shell(serial,'sh','-c',commands).decode(errors='replace').splitlines()
    if len(values)!=len(FIELDS):raise core.ControlError('Không đọc đủ cài đặt điện thoại. Kiểm tra kết nối USB.')
    result={}
    for name,raw in zip(FIELDS,values):
        value=int(raw) if re.fullmatch(r'-?\d+',raw.strip()) else None
        result[name]=bool(value) if name in BOOLEAN and value is not None else value
    result['media_volume']=volume(serial,'3')
    result['ring_volume']=volume(serial,'2')
    return result


def validate(changes):
    if not isinstance(changes,dict) or not changes:raise ValueError('Chọn cài đặt cần thay đổi.')
    if set(changes)-set(FIELDS)-{'media_volume','ring_volume'}:raise ValueError('Cài đặt không nằm trong danh sách hỗ trợ.')
    for name,value in changes.items():
        if name in BOOLEAN:
            if type(value) is not bool:raise ValueError('Giá trị bật/tắt không hợp lệ.')
        elif type(value) is not int:raise ValueError('Giá trị cài đặt phải là số nguyên.')
        elif name=='brightness' and not 5<=value<=255:raise ValueError('Độ sáng phải nằm trong khoảng 5–255.')
        elif name=='screen_timeout' and value not in TIMEOUTS:raise ValueError('Thời gian tắt màn hình không được hỗ trợ.')
        elif name.endswith('_volume') and not 0<=value<=100:raise ValueError('Âm lượng không hợp lệ.')


def apply(serial, changes):
    validate(changes)  # Validate all fields before the first device write.
    before=read(serial)
    for name,value in changes.items():
        supported=before.get(name)
        if supported is None:raise core.ControlError('Điện thoại không hỗ trợ mục '+name+'.')
        if name.endswith('_volume') and not supported['min']<=value<=supported['max']:
            raise ValueError('Âm lượng ngoài giới hạn của điện thoại.')
    for name,value in changes.items():
        if name.endswith('_volume'):
            stream='3' if name=='media_volume' else '2'
            raw=core.shell(serial,'cmd','media_session','volume','--stream',stream,'--set',value).decode(errors='replace')
            if 'Exception' in raw or 'Error' in raw:
                raise core.ControlError('Android đang chặn đổi âm lượng, có thể do chế độ Im lặng/Không làm phiền. Mở Âm thanh trong Cài đặt để kiểm tra.')
        else:
            namespace,key=FIELDS[name]
            core.shell(serial,'settings','put',namespace,key,int(value) if name in BOOLEAN else value)
    after=read(serial)
    for name,value in changes.items():
        actual=after[name]['value'] if name.endswith('_volume') else after[name]
        if actual!=value:raise core.ControlError('Android chưa áp dụng '+name+'. Hãy đọc lại trạng thái.')
    return after
