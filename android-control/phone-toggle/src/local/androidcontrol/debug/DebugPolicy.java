package local.androidcontrol.debug;

/** Only these debugging flags are writable. No exported command receiver. */
public final class DebugPolicy {
    public static final String DEV="development_settings_enabled", USB="adb_enabled", WIFI="adb_wifi_enabled";
    public interface Store {int read(String key); void write(String key,int value);}
    private final Store store;
    public DebugPolicy(Store store){this.store=store;}
    public boolean bothOn(){return store.read(DEV)==1 && store.read(USB)==1;}
    public void both(boolean enabled){
        if(enabled){store.write(DEV,1);store.write(USB,1);verify(DEV,1);verify(USB,1);}
        else {store.write(WIFI,0);store.write(USB,0);store.write(DEV,0);verify(USB,0);verify(DEV,0);}
    }
    public void usb(boolean enabled){
        if(enabled){store.write(DEV,1);verify(DEV,1);}
        store.write(USB,enabled?1:0);verify(USB,enabled?1:0);
    }
    public void developer(boolean enabled){
        if(!enabled){both(false);return;}
        store.write(DEV,1);verify(DEV,1);
    }
    private void verify(String key,int expected){
        if(store.read(key)!=expected)throw new IllegalStateException("Android chưa xác nhận thay đổi. Kiểm tra cài đặt hệ thống hoặc Tự động chặn.");
    }
}
