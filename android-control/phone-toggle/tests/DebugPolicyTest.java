import local.androidcontrol.debug.DebugPolicy;
import java.util.*;
public class DebugPolicyTest {
  static class Fake implements DebugPolicy.Store {
    Map<String,Integer> values=new HashMap<>();List<String> writes=new ArrayList<>();boolean deny=false,ignore=false;
    public int read(String key){return values.getOrDefault(key,0);}
    public void write(String key,int value){if(deny)throw new SecurityException("denied");writes.add(key+"="+value);if(!ignore)values.put(key,value);}
  }
  static void check(boolean value){if(!value)throw new AssertionError();}
  public static void main(String[] args){
    Fake f=new Fake();DebugPolicy p=new DebugPolicy(f);
    check(!p.bothOn());check(f.writes.isEmpty());
    p.both(true);check(p.bothOn());check(f.writes.equals(Arrays.asList("development_settings_enabled=1","adb_enabled=1")));
    f.writes.clear();p.both(false);check(!p.bothOn());check(f.writes.equals(Arrays.asList("adb_wifi_enabled=0","adb_enabled=0","development_settings_enabled=0")));
    f.writes.clear();p.usb(true);check(p.bothOn());check(!f.writes.contains("adb_wifi_enabled=1"));
    f.writes.clear();p.usb(false);check(f.read(DebugPolicy.DEV)==1);check(f.writes.equals(Arrays.asList("adb_enabled=0")));
    p.developer(false);check(f.read(DebugPolicy.DEV)==0&&f.read(DebugPolicy.USB)==0);
    f.deny=true;f.writes.clear();try{p.both(true);throw new AssertionError();}catch(SecurityException expected){}check(f.writes.isEmpty());
    f.deny=false;f.ignore=true;try{p.both(true);throw new AssertionError();}catch(IllegalStateException expected){}
    System.out.println("8 phone toggle policy checks passed");
  }
}
