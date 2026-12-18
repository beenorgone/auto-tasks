package local.androidcontrol.debug;
import android.app.PendingIntent;
import android.content.Intent;
import android.os.Build;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;
import android.widget.Toast;

public class DebugTile extends TileService {
    @Override public void onStartListening(){update();}
    private void update(){
        Tile tile=getQsTile();if(tile==null)return;
        DebugStore s=new DebugStore(this);boolean on=new DebugPolicy(s).bothOn();
        tile.setLabel("USB Debug");tile.setState(s.allowed()?(on?Tile.STATE_ACTIVE:Tile.STATE_INACTIVE):Tile.STATE_UNAVAILABLE);
        if(Build.VERSION.SDK_INT>=29)tile.setSubtitle(!s.allowed()?"Cần cấp quyền":on?"Bật · chạm để tắt":"Tắt / một phần · chạm để bật");
        tile.updateTile();
    }
    @Override public void onClick(){
        super.onClick();
        if(isLocked()){unlockAndRun(this::toggle);return;}
        toggle();
    }
    private void toggle(){
        DebugStore s=new DebugStore(this);
        if(!s.allowed()){showApp();return;}
        DebugPolicy p=new DebugPolicy(s);boolean enable=!p.bothOn();
        try{p.both(enable);Toast.makeText(this,enable?"Đã bật USB debugging và nhà phát triển":"Đã tắt gỡ lỗi và nhà phát triển",Toast.LENGTH_SHORT).show();}
        catch(RuntimeException e){Toast.makeText(this,"Không hoàn tất: "+e.getMessage(),Toast.LENGTH_LONG).show();}
        update();
    }
    private void showApp(){
        Intent intent=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if(Build.VERSION.SDK_INT>=34)startActivityAndCollapse(PendingIntent.getActivity(this,0,intent,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT));
        else startActivityAndCollapse(intent);
    }
}
