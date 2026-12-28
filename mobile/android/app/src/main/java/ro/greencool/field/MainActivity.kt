package ro.greencool.field

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.MotionEvent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.util.Base64
import android.app.AlertDialog
import com.google.zxing.integration.android.IntentIntegrator
import java.io.ByteArrayOutputStream
import android.widget.*
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.util.UUID
import java.util.concurrent.Executors

class MainActivity:Activity() {
    private var targetJob=""
    private var targetCategory="after"
    private var scannedCode=""
    private val worker=Executors.newSingleThreadExecutor()
    private lateinit var root:LinearLayout
    private lateinit var status:TextView
    private val api by lazy { Api(this) }
    private fun column()=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; setPadding(20,12,20,12) }
    private fun label(text:String)=TextView(this).apply { this.text=text; textSize=16f; setPadding(0,8,0,8) }
    private fun input(parent:LinearLayout,hint:String,secret:Boolean=false):EditText {
        val v=EditText(this).apply { this.hint=hint; isSingleLine=true
            if (secret) inputType=android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD }
        parent.addView(v); return v
    }
    private fun button(parent:LinearLayout,name:String,action:()->Unit) {
        parent.addView(Button(this).apply { text=name; setOnClickListener { action() } })
    }
    private fun runTask(action:()->Unit) {
        worker.execute {
            try { action(); runOnUiThread { render() } }
            catch (e:Exception) { runOnUiThread { status.text=e.message ?: "Operație eșuată." } }
        }
    }
    override fun onCreate(savedInstanceState:Bundle?) { super.onCreate(savedInstanceState); render() }
    private fun render() {
        val state=Vault.read(this)
        val scroll=ScrollView(this)
        root=column(); scroll.addView(root); setContentView(scroll)
        root.addView(label("Green Cool · Teren"))
        status=label(state.optString("message")); root.addView(status)
        if (state.optString("cookie").isEmpty()) {
            val base=input(root,"Adresă HTTPS"); base.setText(state.optString("base"))
            val user=input(root,"Utilizator")
            val pass=input(root,"Parolă",true)
            val otp=input(root,"Cod MFA sau recuperare")
            button(root,"Conectare") {
                val b=base.text.toString().trimEnd('/'); val u=user.text.toString(); val p=pass.text.toString(); val code=otp.text.toString()
                pass.text.clear()
                runTask {
                    val old=Vault.read(this)
                    require(old.optString("owner").isEmpty() || old.optString("owner")==u && old.optString("base")==b) {
                        "Sincronizează datele contului anterior." }
                    api.call("auth/login",JSONObject().put("username",u).put("password",p).put("otp",code),b)
                    Vault.edit(this) { it.put("base",b).put("owner",u) }
                    sync()
                }
            }
            return
        }
        button(root,"Sincronizează") { runTask { sync() } }
        button(root,"Reautentificare") {
            stopService(Intent(this,TrackingService::class.java))
            Vault.edit(this) { it.remove("cookie") }; render()
        }
        button(root,"Verifică și elimină coada") {
            AlertDialog.Builder(this).setMessage("Acțiunile nesincronizate se pierd. Verifică întâi cu dispecerul.")
                .setNegativeButton("Renunță",null).setPositiveButton("Elimină") { _,_ ->
                    Vault.edit(this) { it.remove("actions"); it.remove("clocks") }; render()
                }.show()
        }
        button(root,"Deconectare") { runTask {
            val s=Vault.read(this)
            require((s.optJSONArray("actions")?.length() ?: 0)==0 && (s.optJSONArray("points")?.length() ?: 0)==0 &&
                s.optString("journey").isEmpty()) { "Închide foaia și sincronizează datele." }
            api.call("auth/logout",JSONObject())
            Vault.write(this,JSONObject())
        } }
        val notices=state.optJSONArray("notifications") ?: JSONArray()
        root.addView(label("Notificări"))
        for (i in 0 until notices.length()) root.addView(label(notices.getJSONObject(i).optString("message")))
        root.addView(label("Lucrări alocate"))
        val jobs=state.optJSONArray("jobs") ?: JSONArray()
        for (i in 0 until jobs.length()) {
            val job=jobs.getJSONObject(i)
            val id=job.getString("id")
            val box=column(); root.addView(box)
            box.addView(label(job.optString("service_name")+" · "+job.optString("customer_name")))
            box.addView(label(job.optString("city")+", "+job.optString("address")))
            button(box,"Navigare") {
                val q=Uri.encode(job.optString("city")+" "+job.optString("address"))
                runCatching { startActivity(Intent(Intent.ACTION_VIEW,Uri.parse("geo:0,0?q=$q"))) }
            }
            for (action in listOf("travel","arrive","start","pause","resume","stop")) {
                button(box,action) { runTask { queueClock(id,action); sync() } }
            }
            val requirements=job.optJSONArray("requirements") ?: JSONArray()
            for (r in 0 until requirements.length()) {
                val rule=requirements.getJSONObject(r)
                if (rule.optString("kind")=="checklist") {
                    val code=rule.getString("code")
                    button(box,"Checklist · "+code) { runTask {
                        enqueue("jobs/"+id+"/checklist",JSONObject().put("code",code)); sync()
                    } }
                }
            }
            button(box,"Sună clientul") {
                runCatching { startActivity(Intent(Intent.ACTION_DIAL,Uri.parse("tel:"+job.optString("phone")))) }
            }
            val docs=job.optJSONArray("documents") ?: JSONArray()
            for (d in 0 until docs.length()) {
                val doc=docs.getJSONObject(d)
                button(box,"PDF · "+doc.optString("number")) { openPdf(doc.getString("id")) }
            }
            materialForm(box,id)
            val category=input(box,"Categorie fotografie"); category.setText("after")
            button(box,"Adaugă fotografie") {
                val cat=category.text.toString()
                if (!cat.matches(Regex("[A-Za-z0-9_-]{1,40}"))) { status.text="Categorie invalidă."; return@button }
                targetJob=id; targetCategory=cat
                startActivityForResult(Intent(Intent.ACTION_GET_CONTENT).setType("image/*"),71)
            }
            button(box,"Semnătură client") { sign(id,"client") }
            button(box,"Semnătură tehnician") { sign(id,"technician") }
        }
        root.addView(label("Foaie de parcurs"))
        if (state.optString("journey").isEmpty()) {
            val vehicles=state.optJSONArray("vehicles") ?: JSONArray()
            val codes=(0 until vehicles.length()).map { vehicles.getJSONObject(it).optString("code") }
            val picker=Spinner(this); picker.adapter=ArrayAdapter(this,android.R.layout.simple_spinner_dropdown_item,codes); root.addView(picker)
            val odo=input(root,"Bord plecare")
            button(root,"Pornește foaia") {
                val code=picker.selectedItem?.toString() ?: ""; val n=odo.text.toString()
                runTask { val r=api.call("fleet/journeys/start",JSONObject().put("vehicle_code",code).put("odometer_start",n)) as JSONObject
                    Vault.edit(this) { it.put("journey",r.getString("id")) } }
            }
        } else {
            val consent=CheckBox(this).apply { text="Accept localizarea în această foaie" }; root.addView(consent)
            button(root,"Pornește GPS") {
                if (!consent.isChecked) { status.text="Este necesar acordul."; return@button }
                if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)!=PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION),42)
                    return@button
                }
                runTask {
                    val s=Vault.read(this)
                    val r=api.call("mobile/journeys/${s.getString("journey")}/gps",JSONObject().put("consent",true)) as JSONObject
                    Vault.edit(this) { it.put("gps",r.getString("id")) }
                    runOnUiThread { startForegroundService(Intent(this,TrackingService::class.java)) }
                }
            }
            val odo=input(root,"Bord sosire")
            button(root,"Închide foaia") {
                val n=odo.text.toString()
                stopService(Intent(this,TrackingService::class.java))
                runTask {
                    sync()
                    val s=Vault.read(this)
                    require((s.optJSONArray("points")?.length() ?: 0)==0)
                    val gps=s.optString("gps")
                    if (gps.isNotEmpty()) {
                        api.call("mobile/gps/$gps/stop",JSONObject())
                        Vault.edit(this) { it.remove("gps") }
                    }
                    api.call("fleet/journeys/${s.getString("journey")}/stop",JSONObject().put("odometer_end",n))
                    Vault.edit(this) { it.remove("journey") }
                    sync()
                }
            }
        }
    }
    private fun enqueue(path:String,body:JSONObject) {
        Vault.edit(this) { s ->
            val q=s.optJSONArray("actions") ?: JSONArray()
            q.put(JSONObject().put("path",path).put("body",body)); s.put("actions",q)
        }
    }
    private fun materialForm(box:LinearLayout,job:String) {
        val state=Vault.read(this)
        val products=state.optJSONArray("products") ?: JSONArray()
        val locations=state.optJSONArray("locations") ?: JSONArray()
        val ids=(0 until products.length()).map { products.getJSONObject(it).getString("id") }
        val names=(0 until products.length()).map { products.getJSONObject(it).optString("name") }
        val locs=(0 until locations.length()).map { locations.getJSONObject(it).getString("code") }
        val product=Spinner(this); product.adapter=ArrayAdapter(this,android.R.layout.simple_spinner_dropdown_item,names); box.addView(product)
        if (targetJob==job && scannedCode.isNotEmpty()) {
            val index=(0 until products.length()).firstOrNull {
                val p=products.getJSONObject(it); p.optString("barcode")==scannedCode || p.optString("sku")==scannedCode
            }
            if (index!=null) product.setSelection(index)
        }
        val location=Spinner(this); location.adapter=ArrayAdapter(this,android.R.layout.simple_spinner_dropdown_item,locs); box.addView(location)
        button(box,"Scanează cod") {
            targetJob=job
            IntentIntegrator(this).setDesiredBarcodeFormats(IntentIntegrator.ALL_CODE_TYPES).setPrompt("Scanează codul").initiateScan()
        }
        val quantity=input(box,"Cantitate"); quantity.setText("1")
        val serial=input(box,"Serie")
        button(box,"Consum material") {
            val pi=product.selectedItemPosition; val li=location.selectedItemPosition
            if (pi<0 || li<0) return@button
            val q=quantity.text.toString(); val sn=serial.text.toString()
            runTask {
                val body=JSONObject().put("request_key",UUID.randomUUID().toString()).put("kind","consume")
                    .put("job_id",job).put("product_id",ids[pi]).put("location",locs[li]).put("quantity",q)
                if (sn.isNotEmpty()) body.put("serial",sn)
                enqueue("stock/movements",body); sync()
            }
        }
    }
    override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        val scan=IntentIntegrator.parseActivityResult(requestCode,resultCode,data)
        if (scan!=null && scan.contents!=null) {
            val code=scan.contents
            scannedCode=code
            render()
            val products=Vault.read(this).optJSONArray("products") ?: JSONArray()
            val p=(0 until products.length()).map { products.getJSONObject(it) }.firstOrNull {
                it.optString("barcode")==code || it.optString("sku")==code
            }
            status.text=if (p==null) "Cod necunoscut." else "Produs · "+p.optString("name")
        }
        if (requestCode==71 && resultCode==RESULT_OK && data?.data!=null) {
            val uri=data.data!!; val job=targetJob; val category=targetCategory
            runTask {
                val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                contentResolver.openInputStream(uri)!!.use { BitmapFactory.decodeStream(it,null,bounds) }
                var sample=1
                while (bounds.outWidth/sample>1600 || bounds.outHeight/sample>1600) sample*=2
                val opts=BitmapFactory.Options().apply { inSampleSize=sample }
                val image=contentResolver.openInputStream(uri)!!.use { BitmapFactory.decodeStream(it,null,opts) } ?: error("Imagine invalidă.")
                val bytes=ByteArrayOutputStream().also { image.compress(Bitmap.CompressFormat.JPEG,75,it) }.toByteArray()
                require(bytes.size<=8*1024*1024)
                Vault.edit(this) { s ->
                    val q=s.optJSONArray("actions") ?: JSONArray()
                    q.put(JSONObject().put("path","me/jobs/"+job+"/photos?category="+category)
                        .put("raw",Base64.encodeToString(bytes,Base64.NO_WRAP))); s.put("actions",q)
                }
                sync()
            }
        }
    }
    private fun openPdf(id:String) {
        worker.execute {
            try {
                val bytes=api.getBytes("documents/"+id+"/pdf")
                val file=java.io.File.createTempFile("gc-doc-",".pdf",cacheDir)
                file.writeBytes(bytes)
                runOnUiThread {
                    try {
                        val fd=android.os.ParcelFileDescriptor.open(file,android.os.ParcelFileDescriptor.MODE_READ_ONLY)
                        val pdf=android.graphics.pdf.PdfRenderer(fd)
                        val box=column()
                        val view=ImageView(this).apply { adjustViewBounds=true }; box.addView(view)
                        var pageIndex=0
                        fun renderPage() {
                            val page=pdf.openPage(pageIndex)
                            try {
                                val height=(1000.0*page.height/page.width).toInt().coerceIn(1,2400)
                                val bmp=Bitmap.createBitmap(1000,height,Bitmap.Config.ARGB_8888)
                                bmp.eraseColor(android.graphics.Color.WHITE)
                                page.render(bmp,null,null,android.graphics.pdf.PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                view.setImageBitmap(bmp)
                            } finally { page.close() }
                        }
                        renderPage()
                        button(box,"Pagina anterioară") { if (pageIndex>0) { pageIndex--; renderPage() } }
                        button(box,"Pagina următoare") { if (pageIndex+1<pdf.pageCount) { pageIndex++; renderPage() } }
                        val dialog=AlertDialog.Builder(this).setTitle("Document").setView(ScrollView(this).apply { addView(box) })
                            .setPositiveButton("Închide",null).create()
                        dialog.setOnDismissListener { pdf.close(); fd.close(); file.delete() }; dialog.show()
                    } catch (e:Exception) { file.delete(); status.text=e.message ?: "Document indisponibil." }
                }
            } catch (e:Exception) { runOnUiThread { status.text=e.message ?: "Document indisponibil." } }
        }
    }
    private fun sign(job:String,kind:String) {
        val pad=SignaturePad(this)
        AlertDialog.Builder(this).setTitle("Semnătură pe ecran").setView(pad)
            .setNegativeButton("Renunță",null).setPositiveButton("Salvează") { _,_ ->
                val strokes=pad.strokes()
                if (strokes.length()>0) runTask {
                    enqueue("me/jobs/"+job+"/signature",JSONObject().put("kind",kind).put("signature",strokes)); sync()
                }
            }.show()
    }
    private fun queueClock(job:String,action:String) {
        Vault.edit(this) { s ->
            val q=s.optJSONArray("clocks") ?: JSONArray()
            val expected=if (q.length()>0) q.getJSONObject(q.length()-1).getString("request_key") else s.optString("checkpoint").ifEmpty { null }
            q.put(JSONObject().put("request_key",UUID.randomUUID().toString()).put("job",job).put("action",action)
                .put("occurred_at",Instant.now().toString()).put("expected_key",expected ?: JSONObject.NULL))
            s.put("clocks",q)
            val actions=s.optJSONArray("actions") ?: JSONArray()
            val event=q.getJSONObject(q.length()-1)
            val body=JSONObject(event.toString()); body.remove("job")
            actions.put(JSONObject().put("path","mobile/jobs/$job/clock").put("body",body)
                .put("clock",event.getString("request_key")))
            s.put("actions",actions)
        }
    }
    private fun sync() {
        while (true) {
            val q=Vault.read(this).optJSONArray("actions") ?: JSONArray()
            if (q.length()==0) break
            val action=q.getJSONObject(0)
            if (action.has("raw")) api.bytes(action.getString("path"),Base64.decode(action.getString("raw"),Base64.NO_WRAP),"image/jpeg")
            else api.call(action.getString("path"),action.getJSONObject("body"))
            Vault.edit(this) { s ->
                val all=s.optJSONArray("actions") ?: JSONArray(); all.remove(0); s.put("actions",all)
                if (action.has("clock")) {
                    val clocks=s.optJSONArray("clocks") ?: JSONArray()
                    if (clocks.length()>0) clocks.remove(0)
                    s.put("clocks",clocks)
                }
            }
        }
        GpsSync.flush(this)
        val jobs=api.call("mobile/jobs") as JSONArray
        val products=api.call("stock/products") as JSONArray
        val locations=api.call("stock/locations") as JSONArray
        val vehicles=api.call("fleet/vehicles") as JSONArray
        val checkpoint=api.call("mobile/checkpoint") as JSONObject
        val notices=api.call("notifications") as JSONArray
        Vault.edit(this) { it.put("jobs",jobs).put("products",products).put("locations",locations).put("vehicles",vehicles)
            .put("notifications",notices).put("checkpoint",checkpoint.optString("request_key").takeUnless { k -> k=="null" } ?: "")
            .put("message","Sincronizat.") }
    }
    override fun onDestroy() { worker.shutdown(); super.onDestroy() }
}

class SignaturePad(context:android.content.Context):View(context) {
    private val lines=JSONArray()
    private val paint=Paint(Paint.ANTI_ALIAS_FLAG).apply { color=android.graphics.Color.BLUE; strokeWidth=3f; style=Paint.Style.STROKE }
    private val paths=mutableListOf<Path>()
    override fun onTouchEvent(e:MotionEvent):Boolean {
        val x=(e.x/width).coerceIn(0f,1f); val y=(e.y/height).coerceIn(0f,1f)
        if (e.action==MotionEvent.ACTION_DOWN && lines.length()<10) {
            lines.put(JSONArray().put(JSONArray().put(x.toDouble()).put(y.toDouble())))
            paths.add(Path().apply { moveTo(e.x,e.y) })
        } else if (e.action==MotionEvent.ACTION_MOVE && lines.length()>0) {
            val line=lines.getJSONArray(lines.length()-1)
            if (line.length()<200) { line.put(JSONArray().put(x.toDouble()).put(y.toDouble())); paths.last().lineTo(e.x,e.y) }
        }
        invalidate(); return true
    }
    override fun onMeasure(widthMeasureSpec:Int,heightMeasureSpec:Int) {
        setMeasuredDimension(MeasureSpec.getSize(widthMeasureSpec),(240*resources.displayMetrics.density).toInt())
    }
    override fun onDraw(canvas:Canvas) { super.onDraw(canvas); paths.forEach { canvas.drawPath(it,paint) } }
    fun strokes():JSONArray {
        val out=JSONArray()
        for (i in 0 until lines.length()) if (lines.getJSONArray(i).length()>=2) out.put(lines.getJSONArray(i))
        return out
    }
}
