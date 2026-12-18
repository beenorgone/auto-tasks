package local.androidcontrol.debug;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.StatusBarManager;
import android.content.ComponentName;
import android.content.Intent;
import android.database.ContentObserver;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.Icon;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.provider.Settings;
import android.service.quicksettings.TileService;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public class MainActivity extends Activity {
    private DebugStore store;
    private DebugPolicy policy;
    private TextView state,permission,message;
    private Button usb,developer,on,off;
    private boolean writing;
    private final Handler handler=new Handler();
    private final ContentObserver observer=new ContentObserver(handler){@Override public void onChange(boolean self){if(!writing)render();}};
    private int dp(int x){return (int)(getResources().getDisplayMetrics().density*x+.5f);}
    private TextView text(LinearLayout parent,String value,int size,boolean bold){
        TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(Color.rgb(32,40,55));
        if(bold)view.setTypeface(null,Typeface.BOLD);
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1,-2);params.setMargins(0,dp(8),0,dp(8));parent.addView(view,params);return view;
    }
    private Button button(LinearLayout parent,String title,boolean primary,View.OnClickListener listener){
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextSize(15);b.setMinHeight(dp(52));
        b.setTextColor(primary?Color.WHITE:Color.rgb(23,105,210));
        GradientDrawable bg=new GradientDrawable();bg.setColor(primary?Color.rgb(23,105,210):Color.WHITE);bg.setCornerRadius(dp(10));bg.setStroke(dp(1),Color.rgb(211,221,235));b.setBackground(bg);
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(54));p.setMargins(0,dp(5),0,dp(5));parent.addView(b,p);b.setOnClickListener(listener);return b;
    }
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);store=new DebugStore(this);policy=new DebugPolicy(store);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackgroundColor(Color.rgb(243,246,251));
        LinearLayout box=new LinearLayout(this);box.setOrientation(1);box.setPadding(dp(20),dp(18),dp(20),dp(24));scroll.addView(box);setContentView(scroll);
        text(box,"USB Debug",27,true);
        text(box,"Bật hoặc tắt ngay trên điện thoại, kể cả khi đã ngắt kết nối máy tính.",14,false);
        state=text(box,"Đang đọc trạng thái…",18,true);
        permission=text(box,"",13,false);
        on=button(box,"Bật cả hai",true,v->change(()->policy.both(true)));
        off=button(box,"Tắt cả hai",false,v->confirmOff());
        text(box,"Điều khiển riêng",14,true);
        usb=button(box,"USB debugging",false,v->change(()->policy.usb(store.read(DebugPolicy.USB)!=1)));
        developer=button(box,"Tùy chọn nhà phát triển",false,v->{if(store.read(DebugPolicy.DEV)==1)confirmOff();else change(()->policy.developer(true));});
        message=text(box,"",14,false);message.setTextColor(Color.rgb(65,92,126));
        button(box,"Thêm nút vào bảng cài đặt nhanh",false,v->addTile());
        button(box,"Mở Tùy chọn nhà phát triển",false,v->{try{startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));}catch(RuntimeException e){startActivity(new Intent(Settings.ACTION_DEVICE_INFO_SETTINGS));}});
        text(box,"Tắt cả hai sẽ ngắt ADB qua USB và Wi-Fi. Bật cả hai chỉ bật USB debugging; không bật ADB qua Wi-Fi. Tiện ích không dùng Internet, không đọc tin nhắn hay danh bạ.",12,false);
        render();
    }
    @Override protected void onResume(){super.onResume();getContentResolver().registerContentObserver(Settings.Global.getUriFor(DebugPolicy.USB),false,observer);getContentResolver().registerContentObserver(Settings.Global.getUriFor(DebugPolicy.DEV),false,observer);render();}
    @Override protected void onPause(){getContentResolver().unregisterContentObserver(observer);super.onPause();}
    private String label(int value){return value==1?"BẬT":value==0?"TẮT":"Chưa đọc được";}
    private void render(){
        int u=store.read(DebugPolicy.USB),d=store.read(DebugPolicy.DEV);boolean allowed=store.allowed();
        state.setText("USB debugging: "+label(u)+"\nNhà phát triển: "+label(d));
        permission.setText(allowed?"Đã cấp quyền · Có thể dùng không cần máy tính":"Chưa cấp quyền. Cắm USB vào máy tính để cấp quyền một lần.");
        for(Button b:new Button[]{on,off,usb,developer})b.setEnabled(allowed&&!writing);
        usb.setText((u==1?"Tắt":"Bật")+" USB debugging");developer.setText((d==1?"Tắt":"Bật")+" Tùy chọn nhà phát triển");
    }
    private void confirmOff(){new AlertDialog.Builder(this).setTitle("Tắt gỡ lỗi và nhà phát triển?").setMessage("Kết nối điều khiển từ máy tính sẽ ngắt. Bạn có thể mở lại bằng nút Bật cả hai trong app USB Debug hoặc ô cài đặt nhanh trên điện thoại.").setNegativeButton("Hủy",null).setPositiveButton("Tắt cả hai",(d,w)->change(()->policy.both(false))).show();}
    private void change(Runnable action){
        if(writing)return;writing=true;render();
        try{action.run();message.setText("Đã áp dụng và đọc lại trạng thái.");}
        catch(RuntimeException e){message.setText("Không hoàn tất: "+e.getMessage());}
        finally{writing=false;render();TileService.requestListeningState(this,new ComponentName(this,DebugTile.class));}
    }
    private void addTile(){
        if(Build.VERSION.SDK_INT>=33){getSystemService(StatusBarManager.class).requestAddTileService(new ComponentName(this,DebugTile.class),"USB Debug",Icon.createWithResource(this,R.drawable.ic_tile),getMainExecutor(),result->{message.setText("Nếu chưa thấy ô USB Debug: kéo bảng cài đặt nhanh → Chỉnh sửa → thêm USB Debug.");});}
        else message.setText("Kéo bảng cài đặt nhanh → Chỉnh sửa → thêm ô USB Debug.");
    }
}
