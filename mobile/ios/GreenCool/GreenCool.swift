import SwiftUI
import CoreLocation
import Security
import Foundation
import PhotosUI
import UIKit
import VisionKit
import Vision
import PDFKit

final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session:URLSession,task:URLSessionTask,
                    willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,
                    completionHandler:@escaping(URLRequest?)->Void) { completionHandler(nil) }
}

private enum Vault {
    static func read(_ key: String) -> Data? {
        let q: [String: Any] = [kSecClass as String:kSecClassGenericPassword,
            kSecAttrService as String:"ro.greencool.field", kSecAttrAccount as String:key,
            kSecReturnData as String:true, kSecMatchLimit as String:kSecMatchLimitOne]
        var result: CFTypeRef?
        return SecItemCopyMatching(q as CFDictionary,&result) == errSecSuccess ? result as? Data : nil
    }
    static func write(_ key: String,_ data: Data?) {
        let q: [String: Any] = [kSecClass as String:kSecClassGenericPassword,
            kSecAttrService as String:"ro.greencool.field", kSecAttrAccount as String:key]
        SecItemDelete(q as CFDictionary)
        if let data {
            var item=q
            item[kSecValueData as String]=data
            item[kSecAttrAccessible as String]=kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            SecItemAdd(item as CFDictionary,nil)
        }
    }
}

struct PendingClock: Codable {
    let request_key: String
    let job: String
    let action: String
    let occurred_at: String
    let expected_key: String?
}
struct Point: Codable {
    let id: String
    let recorded_at: String
    let latitude: Double
    let longitude: Double
    let accuracy: Double
}
struct PendingAction: Codable {
    let path: String
    let body: Data
    let media: String
    let clockKey: String?
}
struct Cache: Codable {
    var owner=""
    var jobs: [[String:String]]=[]
    var clocks: [PendingClock]=[]
    var checkpoint: String?
    var gps: String?
    var journey: String?
    var points: [Point]=[]
    var actions: [PendingAction]=[]
    var products: [[String:String]]=[]
    var locations: [[String:String]]=[]
    var details: [String:Data]=[:]
    var notifications: [[String:String]]=[]
}
@MainActor final class FieldStore: NSObject, ObservableObject, CLLocationManagerDelegate {
    @Published var base=UserDefaults.standard.string(forKey:"base") ?? ""
    @Published var username=""
    @Published var password=""
    @Published var otp=""
    @Published var signedIn=false
    @Published var message=""
    @Published var cache=Cache()
    @Published var vehicles: [[String:String]]=[]
    @Published var journeys: [[String:String]]=[]
    @Published var tracking=false
    private let location=CLLocationManager()
    private let session: URLSession
    private let iso: ISO8601DateFormatter = {
        let f=ISO8601DateFormatter()
        f.formatOptions=[.withInternetDateTime,.withFractionalSeconds]
        return f
    }()
    private var file: URL {
        FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask)[0].appendingPathComponent("field-cache.json")
    }
    override init() {
        let config=URLSessionConfiguration.ephemeral
        config.httpCookieStorage=nil
        config.httpShouldSetCookies=false
        config.timeoutIntervalForRequest=20
        session=URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
        super.init()
        location.delegate=self
        if let data=try? Data(contentsOf:file),let c=try? JSONDecoder().decode(Cache.self,from:data) { cache=c }
        if Vault.read("cookie") != nil { signedIn=true }
    }
    private func save() {
        do {
            try FileManager.default.createDirectory(at:file.deletingLastPathComponent(),withIntermediateDirectories:true)
            try JSONEncoder().encode(cache).write(to:file,options:[.atomic,.completeFileProtectionUntilFirstUserAuthentication])
        } catch { message="Salvarea locală a eșuat." }
    }
    private func request(_ path: String,_ method: String="GET",_ body: [String:Any]?=nil,raw:Data?=nil,media:String="application/json") async throws -> Any {
        guard let root=URL(string:base),root.scheme=="https",root.host != nil,
              let url=URL(string:root.absoluteString.trimmingCharacters(in:CharacterSet(charactersIn:"/"))+"/api/v1/"+path)
        else { throw NSError(domain:"Adresă HTTPS invalidă",code:1) }
        var req=URLRequest(url:url)
        req.httpMethod=method
        req.setValue("1",forHTTPHeaderField:"X-GC-Dev")
        if let data=Vault.read("cookie"),let cookie=String(data:data,encoding:.utf8) { req.setValue(cookie,forHTTPHeaderField:"Cookie") }
        if let body { req.httpBody=try JSONSerialization.data(withJSONObject:body); req.setValue("application/json",forHTTPHeaderField:"Content-Type") }
        if let raw { req.httpBody=raw; req.setValue(media,forHTTPHeaderField:"Content-Type") }
        let (data,response)=try await session.data(for:req)
        guard let http=response as? HTTPURLResponse else { throw NSError(domain:"Răspuns invalid",code:2) }
        guard (200..<300).contains(http.statusCode) else {
            let detail=(try? JSONSerialization.jsonObject(with:data) as? [String:Any])?["detail"] as? String
            throw NSError(domain:detail ?? "HTTP \(http.statusCode)",code:http.statusCode)
        }
        if path=="auth/login",let fields=http.allHeaderFields as? [String:String],
           let cookie=HTTPCookie.cookies(withResponseHeaderFields:fields,for:url).first(where:{$0.name=="gc_session"}) {
            Vault.write("cookie",Data(("gc_session="+cookie.value).utf8))
        }
        return data.isEmpty ? NSNull() : try JSONSerialization.jsonObject(with:data,options:[.fragmentsAllowed])
    }
    func login() async {
        do {
            let root=base.trimmingCharacters(in:.whitespacesAndNewlines)
            guard URL(string:root)?.scheme=="https" else { message="Este necesară o adresă HTTPS."; return }
            if !cache.clocks.isEmpty || !cache.actions.isEmpty || !cache.points.isEmpty || cache.journey != nil {
                guard cache.owner==username,UserDefaults.standard.string(forKey:"base")==root else {
                    message="Sincronizează datele contului anterior."; return
                }
            }
            base=root
            Vault.write("cookie",nil)
            _=try await request("auth/login","POST",["username":username,"password":password,"otp":otp])
            guard Vault.read("cookie") != nil else { throw NSError(domain:"Sesiune indisponibilă",code:3) }
            if cache.owner != username { cache=Cache(); cache.owner=username }
            password=""; otp=""; signedIn=true
            UserDefaults.standard.set(root,forKey:"base")
            save(); await sync()
        } catch { message=error.localizedDescription }
    }
    private var syncing=false
    func sync() async {
        guard !syncing else { return }
        syncing=true
        defer { syncing=false }
        while flushing { try? await Task.sleep(nanoseconds:100_000_000) }
        do {
            while let action=cache.actions.first {
                _=try await request(action.path,"POST",raw:action.body,media:action.media)
                cache.actions.removeFirst()
                if let key=action.clockKey { cache.clocks.removeAll { $0.request_key==key } }
                save()
            }
            if let gps=cache.gps,!cache.points.isEmpty {
                while !cache.points.isEmpty {
                    let batch=Array(cache.points.prefix(100))
                    let raw=try JSONSerialization.jsonObject(with:JSONEncoder().encode(batch))
                    _=try await request("mobile/gps/"+gps+"/points","POST",["points":raw])
                    cache.points.removeFirst(batch.count); save()
                }
            }
            let jobs=try await request("mobile/jobs") as? [[String:Any]] ?? []
            cache.details=[:]
            for job in jobs {
                if let id=job["id"] as? String { cache.details[id]=try JSONSerialization.data(withJSONObject:job) }
            }
            cache.jobs=jobs.map { row in row.reduce(into:[String:String]()) { out,pair in
                if let s=pair.value as? String { out[pair.key]=s }
            }}
            let checkpoint=try await request("mobile/checkpoint") as? [String:Any]
            cache.checkpoint=checkpoint?["request_key"] as? String
            let ps=try await request("stock/products") as? [[String:Any]] ?? []
            cache.products=ps.map { $0.reduce(into:[String:String]()) { d,p in
                if let v=p.value as? String { d[p.key]=v }
                if let v=p.value as? Bool { d[p.key]=v ? "true":"false" }
            }}
            let ls=try await request("stock/locations") as? [[String:Any]] ?? []
            cache.locations=ls.map { $0.compactMapValues { $0 as? String } }
            let notices=try await request("notifications") as? [[String:Any]] ?? []
            cache.notifications=notices.map { $0.compactMapValues { $0 as? String } }
            let vs=try await request("fleet/vehicles") as? [[String:Any]] ?? []
            vehicles=vs.map { $0.compactMapValues { $0 as? String } }
            let js=try await request("fleet/journeys") as? [[String:Any]] ?? []
            journeys=js.map { $0.compactMapValues { $0 as? String } }
            save(); message="Sincronizat."
        } catch { message="Sincronizare oprită · "+error.localizedDescription }
    }
    func clock(_ job:String,_ action:String) async {
        let expected=cache.clocks.last?.request_key ?? cache.checkpoint
        let key=UUID().uuidString.lowercased()
        let stamp=iso.string(from:Date())
        cache.clocks.append(PendingClock(request_key:key,job:job,action:action,occurred_at:stamp,expected_key:expected))
        let body: [String:Any]=["request_key":key,"action":action,"occurred_at":stamp,"expected_key":expected as Any? ?? NSNull()]
        enqueue("mobile/jobs/"+job+"/clock",body:body,clockKey:key)
        await sync()
    }
    private func enqueue(_ path:String,body:[String:Any],clockKey:String?=nil) {
        guard let data=try? JSONSerialization.data(withJSONObject:body) else { message="Date invalide."; return }
        cache.actions.append(PendingAction(path:path,body:data,media:"application/json",clockKey:clockKey)); save()
    }
    func checklist(_ job:String,_ code:String) async {
        enqueue("jobs/"+job+"/checklist",body:["code":code]); await sync()
    }
    func signature(_ job:String,_ kind:String,_ strokes:[[[Double]]]) async {
        enqueue("me/jobs/"+job+"/signature",body:["kind":kind,"signature":strokes]); await sync()
    }
    func material(_ job:String,_ product:String,_ location:String,_ quantity:String,_ serial:String) async {
        var body: [String:Any]=["request_key":UUID().uuidString.lowercased(),"kind":"consume","job_id":job,
                               "product_id":product,"location":location,"quantity":quantity]
        if !serial.isEmpty { body["serial"]=serial }
        enqueue("stock/movements",body:body); await sync()
    }
    func photo(_ job:String,_ category:String,_ data:Data) async {
        guard category.range(of:"^[A-Za-z0-9_-]{1,40}$",options:.regularExpression) != nil, data.count<=8*1024*1024 else {
            message="Categorie sau fotografie invalidă."; return
        }
        cache.actions.append(PendingAction(path:"me/jobs/"+job+"/photos?category="+category,body:data,media:"image/jpeg",clockKey:nil))
        save(); await sync()
    }
    func startJourney(_ vehicle:String,_ odometer:String) async {
        do {
            let r=try await request("fleet/journeys/start","POST",["vehicle_code":vehicle,"odometer_start":odometer]) as? [String:Any]
            cache.journey=r?["id"] as? String; save(); await sync()
        } catch { message=error.localizedDescription }
    }
    func startGPS() async {
        guard let journey=cache.journey else { return }
        guard CLLocationManager.locationServicesEnabled() else { message="Localizarea este dezactivată."; return }
        location.requestWhenInUseAuthorization()
        guard location.authorizationStatus == .authorizedWhenInUse || location.authorizationStatus == .authorizedAlways else {
            message="Acordă acces la localizare și apasă din nou."; return
        }
        do {
            let r=try await request("mobile/journeys/"+journey+"/gps","POST",["consent":true]) as? [String:Any]
            cache.gps=r?["id"] as? String; save()
            guard cache.gps != nil else { return }
            location.desiredAccuracy=kCLLocationAccuracyHundredMeters
            location.distanceFilter=50
            location.allowsBackgroundLocationUpdates=true
            location.showsBackgroundLocationIndicator=true
            tracking=true; location.startUpdatingLocation()
        } catch { message=error.localizedDescription }
    }
    func locationManager(_ manager:CLLocationManager,didUpdateLocations locations:[CLLocation]) {
        guard tracking else { return }
        for l in locations where l.horizontalAccuracy>=0 && l.horizontalAccuracy<=100 && abs(l.timestamp.timeIntervalSinceNow)<30 {
            cache.points.append(Point(id:UUID().uuidString.lowercased(),recorded_at:iso.string(from:l.timestamp),
                latitude:(l.coordinate.latitude*1e6).rounded()/1e6,longitude:(l.coordinate.longitude*1e6).rounded()/1e6,
                accuracy:(l.horizontalAccuracy*100).rounded()/100))
        }
        save()
        if cache.points.count >= 5 { Task { await flushPoints() } }
    }
    private var flushing=false
    private func flushPoints() async {
        guard !flushing,!syncing,let gps=cache.gps,!cache.points.isEmpty else { return }
        flushing=true
        defer { flushing=false }
        let batch=Array(cache.points.prefix(100))
        do {
            let raw=try JSONSerialization.jsonObject(with:JSONEncoder().encode(batch))
            _=try await request("mobile/gps/"+gps+"/points","POST",["points":raw])
            let ids=Set(batch.map(\.id))
            cache.points.removeAll { ids.contains($0.id) }; save()
        } catch { message="Punctele GPS rămân în coada locală." }
    }
    func stopJourney(_ odometer:String) async {
        tracking=false; location.stopUpdatingLocation(); location.allowsBackgroundLocationUpdates=false
        await sync()
        guard cache.points.isEmpty,let journey=cache.journey else { return }
        do {
            if let gps=cache.gps { _=try await request("mobile/gps/"+gps+"/stop","POST",[:]); cache.gps=nil; save() }
            _=try await request("fleet/journeys/"+journey+"/stop","POST",["odometer_end":odometer])
            cache.journey=nil; save(); await sync()
        } catch { message=error.localizedDescription }
    }
    func pdf(_ id:String) async -> Data? {
        guard let root=URL(string:base),root.scheme=="https",
              let url=URL(string:root.absoluteString.trimmingCharacters(in:CharacterSet(charactersIn:"/"))+"/api/v1/documents/"+id+"/pdf"),
              let cookie=Vault.read("cookie"),let token=String(data:cookie,encoding:.utf8) else { return nil }
        var req=URLRequest(url:url); req.setValue(token,forHTTPHeaderField:"Cookie")
        do {
            let (data,response)=try await session.data(for:req)
            guard (response as? HTTPURLResponse)?.statusCode==200 else { return nil }
            return data
        } catch { message=error.localizedDescription; return nil }
    }
    func discardQueue() {
        cache.actions=[]; cache.clocks=[]; save(); message="Coada de acțiuni a fost eliminată. Verifică lucrarea în dispecerat."
    }
    func reauthenticate() {
        Vault.write("cookie",nil); username=cache.owner; password=""; otp=""; signedIn=false
    }
    func logout() async {
        guard cache.clocks.isEmpty && cache.actions.isEmpty && cache.points.isEmpty && cache.journey==nil else {
            message="Închide foaia și sincronizează datele înainte de deconectare."; return
        }
        do {
            _=try await request("auth/logout","POST",[:])
            Vault.write("cookie",nil); cache=Cache(); save(); signedIn=false
        } catch { message=error.localizedDescription }
    }
}

@main struct GreenCoolApp: App {
    @StateObject private var store=FieldStore()
    var body: some Scene {
        WindowGroup { FieldView().environmentObject(store) }
    }
}
struct FieldView: View {
    @EnvironmentObject var s: FieldStore
    @State private var vehicle=""
    @State private var start=""
    @State private var end=""
    @State private var consent=false
    @State private var discard=false
    var body: some View {
        NavigationStack {
            Form {
                Section { Text(s.message).font(.footnote) }
                if !s.signedIn {
                    Section("Conectare") {
                        TextField("Adresă HTTPS",text:$s.base).textInputAutocapitalization(.never).keyboardType(.URL)
                        TextField("Utilizator",text:$s.username).textInputAutocapitalization(.never)
                        SecureField("Parolă",text:$s.password)
                        TextField("Cod MFA sau recuperare",text:$s.otp).textInputAutocapitalization(.never)
                        Button("Conectare") { Task { await s.login() } }
                    }
                } else {
                    Section {
                        Button("Sincronizează") { Task { await s.sync() } }
                        Button("Reautentificare") { s.reauthenticate() }
                        Button("Verifică și elimină coada",role:.destructive) { discard=true }
                            .confirmationDialog("Eliminarea pierde acțiunile nesincronizate. Verifică mai întâi cu dispecerul.",isPresented:$discard) {
                                Button("Elimină coada",role:.destructive) { s.discardQueue() }
                            }
                        Text("În așteptare · \(s.cache.clocks.count) pontaje, \(s.cache.points.count) puncte")
                        Button("Deconectare") { Task { await s.logout() } }
                    }
                    Section("Lucrări alocate") {
                        ForEach(Array(s.cache.jobs.enumerated()),id:\.offset) { _,job in
                            VStack(alignment:.leading) {
                                Text((job["service_name"] ?? "")+" · "+(job["customer_name"] ?? ""))
                                if let phone=job["phone"],let url=URL(string:"tel:"+phone) { Link("Sună clientul",destination:url) }
                                if let city=job["city"],let address=job["address"] {
                                    var components=URLComponents(string:"https://maps.apple.com/")
                                    let _=components?.queryItems=[URLQueryItem(name:"q",value:city+" "+address)]
                                    if let url=components?.url { Link("Navigare",destination:url) }
                                }
                                if let id=job["id"] {
                                    ForEach(["travel","arrive","start","pause","resume","stop"],id:\.self) { action in
                                        Button(action) { Task { await s.clock(id,action) } }
                                    }
                                    NavigationLink("Detalii și materiale") { JobTools(job:id).environmentObject(s) }
                                }
                            }
                        }
                    }
                    Section("Notificări") {
                        ForEach(Array(s.cache.notifications.enumerated()),id:\.offset) { _,n in Text(n["message"] ?? "") }
                    }
                    Section("Foaie de parcurs") {
                        if s.cache.journey==nil {
                            Picker("Autoutilitară",selection:$vehicle) {
                                Text("Alege").tag("")
                                ForEach(Array(s.vehicles.enumerated()),id:\.offset) { _,v in Text(v["code"] ?? "").tag(v["code"] ?? "") }
                            }
                            TextField("Bord plecare",text:$start).keyboardType(.decimalPad)
                            Button("Pornește") { Task { await s.startJourney(vehicle,start) } }
                        } else {
                            Toggle("Accept localizarea în această foaie",isOn:$consent)
                            Button(s.tracking ? "GPS activ" : "Pornește GPS") { Task { await s.startGPS() } }.disabled(!consent || s.tracking)
                            TextField("Bord sosire",text:$end).keyboardType(.decimalPad)
                            Button("Închide foaia") { Task { await s.stopJourney(end) } }
                        }
                    }
                }
            }.navigationTitle("Green Cool Teren")
        }
    }
}

struct JobTools: View {
    @EnvironmentObject var s:FieldStore
    let job:String
    @State private var product=""
    @State private var location=""
    @State private var quantity="1"
    @State private var serial=""
    @State private var category="after"
    @State private var photo:PhotosPickerItem?
    @State private var scan=false
    @State private var pdfData:Data?
    @State private var showPDF=false
    @State private var signatureKind="client"
    @State private var strokes=[[[Double]]]()
    private var requirements:[[String:String]] {
        guard let data=s.cache.details[job],let obj=(try? JSONSerialization.jsonObject(with:data)) as? [String:Any]
        else { return [] }
        return obj["requirements"] as? [[String:String]] ?? []
    }
    private var documents:[[String:String]] {
        guard let data=s.cache.details[job],let obj=(try? JSONSerialization.jsonObject(with:data)) as? [String:Any]
        else { return [] }
        return obj["documents"] as? [[String:String]] ?? []
    }
    var body: some View {
        Form {
            Section("Documente") {
                ForEach(Array(documents.enumerated()),id:\.offset) { _,d in
                    Button(d["number"] ?? "PDF") {
                        Task { if let id=d["id"],let data=await s.pdf(id) { pdfData=data; showPDF=true } }
                    }
                }
            }
            Section("Checklist") {
                ForEach(Array(requirements.filter { $0["kind"]=="checklist" }.enumerated()),id:\.offset) { _,r in
                    Button(r["code"] ?? "") { Task { await s.checklist(job,r["code"] ?? "") } }
                }
            }
            Section("Materiale") {
                Picker("Produs",selection:$product) {
                    Text("Alege").tag("")
                    ForEach(Array(s.cache.products.enumerated()),id:\.offset) { _,p in Text(p["name"] ?? "").tag(p["id"] ?? "") }
                }
                Button("Scanează cod") { scan=true }.sheet(isPresented:$scan) {
                    CodeScanner { value in
                        scan=false
                        if let p=s.cache.products.first(where: { $0["barcode"]==value || $0["sku"]==value }) { product=p["id"] ?? "" }
                        else { s.message="Cod necunoscut." }
                    }
                }
                Picker("Locație",selection:$location) {
                    Text("Alege").tag("")
                    ForEach(Array(s.cache.locations.enumerated()),id:\.offset) { _,l in Text(l["name"] ?? "").tag(l["code"] ?? "") }
                }
                TextField("Cantitate",text:$quantity).keyboardType(.decimalPad)
                TextField("Serie, dacă este cazul",text:$serial)
                Button("Înregistrează consum") { Task { await s.material(job,product,location,quantity,serial) } }
                    .disabled(product.isEmpty || location.isEmpty)
            }
            Section("Fotografie") {
                TextField("Categorie",text:$category)
                PhotosPicker("Alege fotografie",selection:$photo,matching:.images)
                    .onChange(of:photo) { item in
                        Task {
                            if let data=try? await item?.loadTransferable(type:Data.self),let image=UIImage(data:data),
                               let jpeg=image.jpegData(compressionQuality:0.75) { await s.photo(job,category,jpeg) }
                        }
                    }
            }
            Section("Semnătură desenată") {
                Picker("Tip",selection:$signatureKind) { Text("Client").tag("client"); Text("Tehnician").tag("technician") }
                GeometryReader { geo in
                    Canvas { ctx,size in
                        for stroke in strokes {
                            var path=Path()
                            for (i,p) in stroke.enumerated() {
                                let point=CGPoint(x:p[0]*size.width,y:p[1]*size.height)
                                if i==0 { path.move(to:point) } else { path.addLine(to:point) }
                            }
                            ctx.stroke(path,with:.color(.blue),lineWidth:2)
                        }
                    }.background(Color.gray.opacity(0.1))
                    .gesture(DragGesture(minimumDistance:0).onChanged { v in
                        let p=[min(1,max(0,v.location.x/geo.size.width)),min(1,max(0,v.location.y/geo.size.height))]
                        if strokes.isEmpty || strokes.last!.count>=200 { if strokes.count<10 { strokes.append([p]) } }
                        else { strokes[strokes.count-1].append(p) }
                    }.onEnded { _ in
                        if let last=strokes.last,last.count<2 { strokes.removeLast() }
                        else if strokes.count<10 { strokes.append([]) }
                    })
                }.frame(height:150)
                Button("Șterge desenul") { strokes=[] }
                Button("Salvează semnătura") {
                    let valid=strokes.filter { $0.count>=2 }
                    Task { await s.signature(job,signatureKind,valid); strokes=[] }
                }.disabled(strokes.allSatisfy { $0.count<2 })
            }
            Section { Text(s.message); Text("Acțiuni în așteptare · \(s.cache.actions.count)") }
        }.navigationTitle("Fișă lucrare")
        .sheet(isPresented:$showPDF) { if let pdfData { PdfScreen(data:pdfData) } }
    }
}
struct PdfScreen:UIViewRepresentable {
    let data:Data
    func makeUIView(context:Context) -> PDFKit.PDFView {
        let v=PDFKit.PDFView(); v.autoScales=true; v.document=PDFDocument(data:data); return v
    }
    func updateUIView(_ uiView:PDFKit.PDFView,context:Context) {}
}

struct CodeScanner:UIViewControllerRepresentable {
    let found:(String)->Void
    func makeCoordinator() -> Coordinator { Coordinator(found) }
    func makeUIViewController(context:Context) -> DataScannerViewController {
        let c=DataScannerViewController(recognizedDataTypes:[.barcode()],qualityLevel:.balanced,
                                        recognizesMultipleItems:false,isHighFrameRateTrackingEnabled:false)
        c.delegate=context.coordinator
        if DataScannerViewController.isSupported && DataScannerViewController.isAvailable { try? c.startScanning() }
        return c
    }
    func updateUIViewController(_ controller:DataScannerViewController,context:Context) {}
    static func dismantleUIViewController(_ controller:DataScannerViewController,coordinator:Coordinator) { controller.stopScanning() }
    final class Coordinator:NSObject,DataScannerViewControllerDelegate {
        let found:(String)->Void
        init(_ found:@escaping(String)->Void) { self.found=found }
        func dataScanner(_ dataScanner:DataScannerViewController,didAdd addedItems:[RecognizedItem],allItems:[RecognizedItem]) {
            if let item=addedItems.first,case .barcode(let code)=item,let value=code.payloadStringValue {
                dataScanner.stopScanning(); found(value)
            }
        }
    }
}
