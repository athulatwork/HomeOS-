from homeos.adb import ADBClient
from homeos.tv import TVRemote

adb = ADBClient(device_id="10.133.235.184")
tv = TVRemote(adb)

volume = tv.get_volume()

print(volume)
