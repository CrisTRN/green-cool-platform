package ro.greencool.field

import android.app.*
import android.content.Intent
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.IBinder
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.UUID
import kotlin.math.round

class TrackingService:Service(), LocationListener {
    private lateinit var manager:LocationManager
    private val worker=java.util.concurrent.Executors.newSingleThreadExecutor()
    private var lastSync=0L
    override fun onBind(intent:Intent?):IBinder? = null
    override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
        if (intent?.action=="STOP") { stopSelf(); return START_NOT_STICKY }
        if (Vault.read(this).optString("gps").isEmpty()) { stopSelf(); return START_NOT_STICKY }
        val nm=getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel("gps","Localizare activă",NotificationManager.IMPORTANCE_LOW))
        val stop=PendingIntent.getService(this,0,Intent(this,TrackingService::class.java).setAction("STOP"),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        startForeground(12,Notification.Builder(this,"gps").setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("Green Cool · foaie de parcurs").setContentText("Localizare activă")
            .addAction(Notification.Action.Builder(null,"Oprește GPS",stop).build()).setOngoing(true).build())
        manager=getSystemService(LocationManager::class.java)
        try { manager.requestLocationUpdates(LocationManager.GPS_PROVIDER,30000L,50f,this) }
        catch (_:SecurityException) { stopSelf() }
        return START_NOT_STICKY
    }
    override fun onLocationChanged(l:Location) {
        if (!l.hasAccuracy() || l.accuracy>100 || l.accuracy<0) return
        Vault.edit(this) { s ->
            if (s.optString("gps").isNotEmpty()) {
                val points=s.optJSONArray("points") ?: JSONArray()
                points.put(JSONObject().put("id",UUID.randomUUID().toString())
                    .put("recorded_at",Instant.ofEpochMilli(l.time).truncatedTo(ChronoUnit.MILLIS).toString())
                    .put("latitude",round(l.latitude*1e6)/1e6).put("longitude",round(l.longitude*1e6)/1e6)
                    .put("accuracy",round(l.accuracy*100.0)/100.0))
                s.put("points",points)
            }
        }
        if (System.currentTimeMillis()-lastSync>60000) {
            lastSync=System.currentTimeMillis()
            worker.execute { runCatching { GpsSync.flush(applicationContext) } }
        }
    }
    override fun onProviderEnabled(provider:String) {}
    override fun onProviderDisabled(provider:String) {}
    override fun onStatusChanged(provider:String?,status:Int,extras:android.os.Bundle?) {}
    override fun onDestroy() { if (::manager.isInitialized) manager.removeUpdates(this); worker.shutdown(); super.onDestroy() }
}
