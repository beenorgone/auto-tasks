package local.androidcontrol.debug;
import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.provider.Settings;

public final class DebugStore implements DebugPolicy.Store {
    private final Context context;
    public DebugStore(Context context){this.context=context;}
    public boolean allowed(){return context.checkSelfPermission(Manifest.permission.WRITE_SECURE_SETTINGS)==PackageManager.PERMISSION_GRANTED;}
    public int read(String key){try{return Settings.Global.getInt(context.getContentResolver(),key,-1);}catch(RuntimeException e){return -1;}}
    public void write(String key,int value){
        if(!allowed())throw new SecurityException("Chưa được cấp quyền đổi cài đặt. Cắm USB vào máy tính để cấp quyền một lần.");
        if(!DebugPolicy.DEV.equals(key)&&!DebugPolicy.USB.equals(key)&&!DebugPolicy.WIFI.equals(key))throw new SecurityException("Cài đặt không được hỗ trợ.");
        if(value!=0&&value!=1)throw new IllegalArgumentException("Giá trị không hợp lệ.");
        if(DebugPolicy.WIFI.equals(key)&&value!=0)throw new SecurityException("Tiện ích không bật ADB qua Wi-Fi.");
        if(!Settings.Global.putInt(context.getContentResolver(),key,value))throw new IllegalStateException("Không ghi được cài đặt hệ thống.");
    }
}
