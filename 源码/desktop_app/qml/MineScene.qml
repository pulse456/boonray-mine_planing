import QtQuick
import QtQuick3D

Rectangle {
    id: root
    color: "#101b2b"
    property real yaw: -28
    property real pitch: -48
    property real distance: mineScene.sceneRadius * 2.45
    property real panX: 0
    property real panZ: 0
    property real panY: 18
    property bool effects:true
    property bool showLabels: false
    property bool dayMode: true
    property bool socColors: false
    property bool highQuality: true
    property bool showRoadLines: false
    property bool inspectEquipment: false
    property string navigationMode: "pan"
    property string cameraMode: "overview"
    property var selectedTruck: null
    property var labelLayout: ({})
    property var facilityLayout: ({})
    property int projectionTick: 0
    property int vehiclesInFrame: 0
    onYawChanged: Qt.callLater(root.updateLabels)
    onPitchChanged: Qt.callLater(root.updateLabels)
    onDistanceChanged: Qt.callLater(root.updateLabels)
    onPanXChanged: Qt.callLater(root.updateLabels)
    onPanYChanged: Qt.callLater(root.updateLabels)
    onPanZChanged: Qt.callLater(root.updateLabels)
    onInspectEquipmentChanged: Qt.callLater(root.updateLabels)
    function detailAt(x,z) {
        let cx=root.cameraMode==="follow" && root.selectedTruck ? root.selectedTruck.x : root.panX
        let cz=root.cameraMode==="follow" && root.selectedTruck ? root.selectedTruck.z : root.panZ
        return root.highQuality && root.distance<100 && (x-cx)*(x-cx)+(z-cz)*(z-cz)<1600
    }
    function trafficBadge(kind) {
        switch(kind) {
        case "breakdown": return {label:"故障停驶", fill:"#ef91364b", edge:"#ffadab"}
        case "incident_wait": return {label:"故障等待", fill:"#ed713684", edge:"#d0a9ed"}
        case "passing": return {label:"会车限速", fill:"#eb146b64", edge:"#71c9b7"}
        case "single_wait": return {label:"单车道等待", fill:"#ed804f1c", edge:"#f0b65d"}
        case "junction_wait": return {label:"路口等待", fill:"#eb604789", edge:"#bd9fdf"}
        case "downstream_wait": return {label:"下游堵塞", fill:"#ec823e44", edge:"#ee9d98"}
        case "headway_wait": return {label:"跟车等待", fill:"#df414e60", edge:"#9db0c5"}
        default: return {label:"", fill:"#b519283b", edge:"#51718c"}
        }
    }
    function truckShown(tid) {
        return !root.inspectEquipment || (mineScene.selectedFacility.id===undefined && (mineScene.selectedId==="" || mineScene.selectedId===tid))
    }
    Rectangle {
        anchors.fill:parent
        gradient:Gradient {
            GradientStop {position:0;color:root.dayMode ? "#a4c4d7" : "#081522"}
            GradientStop {position:.68;color:root.dayMode ? "#e7ece6" : "#1d3446"}
            GradientStop {position:1;color:root.dayMode ? "#c5c7b6" : "#233b48"}
        }
    }
    function detachFollow() {
        if (root.cameraMode === "follow" && root.selectedTruck) {
            root.panX=root.selectedTruck.x;root.panY=root.selectedTruck.y;root.panZ=root.selectedTruck.z
            root.distance=Math.min(root.distance,45)
        }
        root.cameraMode="overview"
    }
    function panBy(dx,dy) {
        const angle=root.yaw*Math.PI/180
        const tilt=root.pitch*Math.PI/180
        const scale=2*root.distance*Math.tan(24*Math.PI/180)/Math.max(root.height,1)
        const vertical=dy*scale/Math.min(-.14,Math.sin(tilt))
        root.panX+=-dx*scale*Math.cos(angle)+vertical*Math.sin(angle)
        root.panZ+=dx*scale*Math.sin(angle)+vertical*Math.cos(angle)
    }
    function pickAt(x,y) {
        for(let t of mineScene.vehicleSnapshot) {
            let p=root.labelLayout[t.id]
            if(p && p.shown && (root.showLabels || t.id===mineScene.selectedId)
                    && x>=p.sx-23.5 && x<=p.sx+23.5 && y>=p.sy-24 && y<=p.sy) {
                mineScene.selectVehicle(t.id);return
            }
        }
        let hit=view.pick(x,y).objectHit
        if(hit && hit.vehicleId !== undefined)mineScene.selectVehicle(hit.vehicleId)
        else if(hit && hit.facilityId !== undefined)mineScene.selectFacility(hit.facilityId)
    }
    function updateLabels() {
        let boxes=[],fl={},facilityCount=0
        function overlaps(x,y,w,h) {
            return boxes.some(b=>x<b.x+b.w+5 && x+w>b.x-5 && y<b.y+b.h+4 && y+h>b.y-4)
        }
        let fs=mineScene.facilities.slice().sort((a,b)=>(a.id===mineScene.selectedFacility.id ? -1 : b.id===mineScene.selectedFacility.id ? 1 : 0))
        for(let f of fs) {
            let p=view.mapFrom3DScene(Qt.vector3d(f.x,f.y+2,f.z))
            let yardMode=root.cameraMode==="yard" && f.yardSlot!==undefined
            let width=yardMode ? 62 : Math.min(154,f.label.length*11+16)
            let inside=p.z>0 && p.x>30 && p.x<root.width-width && p.y>100 && p.y<root.height-45 && (yardMode || root.distance>=45 || f.id===mineScene.selectedFacility.id) && (!root.inspectEquipment || (mineScene.selectedId==="" && (mineScene.selectedFacility.id===undefined || mineScene.selectedFacility.id===f.id)))
            let show=inside && facilityCount<8 && !overlaps(p.x,p.y-19,width,21)
            fl[f.id]={sx:p.x,sy:p.y,shown:show,w:width}
            if(show){boxes.push({x:p.x,y:p.y-19,w:width,h:21});facilityCount++}
        }
        root.facilityLayout=fl
        let result={},vehicles=mineScene.vehicleSnapshot,count=0,inFrame=0,limit=root.distance<90 ? 26 : 12
        let ordered=vehicles.slice().sort((a,b)=>(a.id===mineScene.selectedId ? -1 : b.id===mineScene.selectedId ? 1 : (a.soc<25 ? -1 : b.soc<25 ? 1 : 0)))
        for(let t of ordered) {
            let center=view.mapFrom3DScene(Qt.vector3d(t.x,t.y,t.z))
            if(root.truckShown(t.id) && center.z>=0 && center.z<=camera.clipFar-camera.clipNear
                    && center.x>=0 && center.x<view.width && center.y>=0 && center.y<view.height) inFrame++
            let p=view.mapFrom3DScene(Qt.vector3d(t.x,t.y+2,t.z))
            let wide=root.trafficBadge(t.trafficKind).label!=="", w=wide ? 122 : 47
            let inside=p.z>0 && p.x>w/2 && p.x<root.width-w/2 && p.y>110 && p.y<root.height-45
            let show=inside && ((count<limit && !overlaps(p.x-w/2,p.y-24,w,24)) || t.id===mineScene.selectedId) && root.truckShown(t.id)
            result[t.id]={sx:p.x,sy:p.y,shown:show}
            if(show){boxes.push({x:p.x-w/2,y:p.y-24,w:w,h:24});count++}
        }
        root.vehiclesInFrame=inFrame;root.labelLayout=result;root.projectionTick++
    }
    Timer { interval: 80;running:root.visible;repeat:true;onTriggered:root.updateLabels() }
    function vehicleScreen(tid) {
        for(let t of mineScene.vehicleSnapshot) if(t.id===tid) return view.mapFrom3DScene(Qt.vector3d(t.x,t.y+2,t.z))
        return Qt.vector3d(-1,-1,-1)
    }
    function resetCamera(mode) {
        if (mode === "follow") return
        if (mode === "yard" && mineScene.swapYard.slots===5) {
            let yard=mineScene.swapYard
            panX=yard.x;panY=yard.y;panZ=yard.z
            yaw=yard.heading-19;pitch=-59;distance=19.8
            return
        }
        if (mode === "repair") {
            yaw=-84.7683;pitch=-70.6755;distance=200
            panX=23.2984;panY=-4.1629;panZ=63.8978
            return
        }
        if (mode === "bench") {
            let p=mineScene.pitCenter
            panX=p.x;panZ=p.z;panY=p.y+6;yaw=-34;pitch=-34;distance=mineScene.sceneRadius*.43
            return
        }
        if (mode === "pit") {
            let p=mineScene.pitCenter
            panX=p.x;panZ=p.z;panY=p.y+12;yaw=-30;pitch=-27;distance=mineScene.sceneRadius*.95
            return
        }
        if (mode === "facility") {
            let selected=mineScene.selectedFacility
            if(selected.id !== undefined) {
                panX=selected.x;panY=selected.y+1;panZ=selected.z
                yaw=(selected.heading || 0)+(selected.kind.indexOf("shovel")>=0 ? -38 : -35);pitch=-22
                distance=selected.kind==="swap_station" ? 9.4 : 7.5
                return
            }
            let facilities=mineScene.facilities
            let targets=facilities.filter(t=>t.kind==="swap_station" && t.active)
            if(targets.length) {
                panX=targets.reduce((s,f)=>s+f.x,0)/targets.length;panZ=targets.reduce((s,f)=>s+f.z,0)/targets.length
                panY=targets.reduce((s,f)=>s+f.y,0)/targets.length+1;yaw=-30;pitch=-38;distance=24
            }
            return
        }
        yaw = mode === "top" ? 0 : -28
        pitch = mode === "top" ? -89 : -48
        distance = mineScene.sceneRadius * (mode === "top" ? 2.25 : 2.45)
        panX = 0; panZ = 0;panY=18
    }
    View3D {
        id: view
        anchors.fill: parent
        environment: SceneEnvironment {
            clearColor: root.dayMode ? "#dce9ee" : "#101b2b"
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
            aoEnabled: root.highQuality
            aoStrength: 32
            aoDistance: .65
            aoSoftness: 35
            aoBias: .12
            aoSampleRate: 2
            specularAAEnabled: true
            fog:Fog {enabled:root.dayMode;density:.12;color:"#d8dfd9";depthEnabled:true;depthNear:root.distance+mineScene.sceneRadius*.45;depthFar:root.distance+mineScene.sceneRadius*2.8}
        }
        Node {
            id: pivot
            x: root.cameraMode === "follow" && root.selectedTruck ? root.selectedTruck.x : root.panX
            z: root.cameraMode === "follow" && root.selectedTruck ? root.selectedTruck.z : root.panZ
            y: root.cameraMode === "follow" && root.selectedTruck ? root.selectedTruck.y : root.panY
            eulerRotation: Qt.vector3d(root.pitch,root.yaw,0)
            PerspectiveCamera { id: camera; z: root.cameraMode === "follow" ? Math.min(root.distance,45) : root.distance; clipNear: .35; clipFar: Math.max(2000,root.distance*3+mineScene.sceneRadius*2); fieldOfView: root.inspectEquipment ? 35 : 48 }
        }
        camera: camera
        DirectionalLight { eulerRotation: Qt.vector3d(-48,-35,0); brightness: root.dayMode ? 1.26 : .7; ambientColor: root.dayMode ? "#637180" : "#425671";castsShadow:root.highQuality && root.distance<120;shadowFactor:55;shadowMapFar:Math.max(30,Math.min(1800,root.distance*3));shadowMapQuality:root.distance<60 ? DirectionalLight.ShadowMapQualityHigh : DirectionalLight.ShadowMapQualityMedium;shadowBias:.025 }
        DirectionalLight { eulerRotation: Qt.vector3d(-30,140,0); brightness: root.dayMode ? .32 : .4;color:root.dayMode ? "#dceafa" : "#8caed0" }
        Texture {id:rockColor;source:"textures/bench61.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
        Texture {id:rockNormal;source:"textures/bench61_normal.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
        Texture {id:gravelColor;source:"textures/track61.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
        Texture {id:gravelNormal;source:"textures/track61_normal.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
        Texture {id:gravelRough;source:"textures/gravel_roughness.png";tilingModeHorizontal:Texture.Repeat;tilingModeVertical:Texture.Repeat;generateMipmaps:true;mipFilter:Texture.Linear}
        Model { geometry: mineScene.terrainGeometry; materials: PrincipledMaterial { baseColor: "#ffffff";baseColorMap:rockColor;normalMap:root.highQuality ? rockNormal : null;normalStrength:.52;vertexColorsEnabled: true; roughness: .96;specularAmount:.12;cullMode: Material.NoCulling } }
        Model { geometry: mineScene.roadGeometry; materials: PrincipledMaterial { baseColor: "#ffffff";baseColorMap:gravelColor;normalMap:root.highQuality ? gravelNormal : null;normalStrength:.62;vertexColorsEnabled: true; roughness: .98;roughnessMap:gravelRough;specularAmount:.12;cullMode: Material.NoCulling } }
        Model {geometry:mineScene.detailGeometry;materials:PrincipledMaterial {baseColor:"#ffffff";vertexColorsEnabled:true;roughness:1;cullMode:Material.NoCulling}}
        Model { visible:root.showRoadLines;geometry: mineScene.markingGeometry; materials: PrincipledMaterial { baseColor:"#dfd4b5";roughness:1;cullMode:Material.NoCulling } }
        SwapYard { record: mineScene.swapYard }
        Repeater3D {
            model: mineScene.shovelPaths
            delegate: StructuralBeam {
                required property var modelData
                visible: mineScene.selectedFacility.id===modelData.facility
                a: Qt.vector3d(modelData.a[0],modelData.a[1],modelData.a[2])
                b: Qt.vector3d(modelData.b[0],modelData.b[1],modelData.b[2])
                thickness: .09
                paint: "#efb859"
            }
        }
        Repeater3D {
            model: mineScene.facilities
            delegate: MineFacility { required property var modelData;record:modelData;detailed:root.detailAt(modelData.x,modelData.z);visible:!root.inspectEquipment || (mineScene.selectedId==="" && (mineScene.selectedFacility.id===undefined || modelData.id===mineScene.selectedFacility.id)) }
        }
        Repeater3D {
            model: mineScene.vehicles
            delegate: HaulTruck { required property var modelData;effects:root.effects;record:modelData;chosen:mineScene.selectedId===modelData.id;socColors:root.socColors;detailed:root.detailAt(modelData.x,modelData.z) || (root.highQuality && chosen);visible:root.truckShown(modelData.id) }
        }
        Model {
            visible:mineScene.selectedFacility.id !== undefined
            geometry:equipmentMeshes.ring
            scale:Qt.vector3d(.7,1,.7)
            position: Qt.vector3d(mineScene.selectedFacility.x || 0,(mineScene.selectedFacility.y || 0)+.08,mineScene.selectedFacility.z || 0)
            materials:PrincipledMaterial {baseColor:"#56b7b0";roughness:1}
        }

    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        preventStealing: true
        cursorShape: pressed ? Qt.ClosedHandCursor : (root.navigationMode==="pan" ? Qt.OpenHandCursor : Qt.ArrowCursor)
        property real startX; property real startY; property real lastX; property real lastY; property bool moved: false
        onPressed: function(mouse) { startX=lastX=mouse.x;startY=lastY=mouse.y;moved=false }
        onPositionChanged: function(mouse) {
            if (!pressed) return
            let dx=mouse.x-lastX,dy=mouse.y-lastY
            if (!moved && Math.abs(mouse.x-startX)+Math.abs(mouse.y-startY)>5) {moved=true;root.detachFollow()}
            if (moved) {
                if ((pressedButtons & Qt.LeftButton) && root.navigationMode==="rotate" && !(mouse.modifiers & Qt.ShiftModifier)) {
                    root.yaw-=dx*.35;root.pitch=Math.max(-89,Math.min(-8,root.pitch-dy*.25))
                } else root.panBy(dx,dy)
            }
            lastX=mouse.x;lastY=mouse.y
        }
        onReleased: function(mouse) {
            if (moved || mouse.button !== Qt.LeftButton) return
            root.pickAt(mouse.x,mouse.y)
        }
        onWheel: function(wheel) { root.distance=Math.max(5,Math.min(6000,root.distance*Math.pow(.86,wheel.angleDelta.y/120)));wheel.accepted=true }
    }
    Repeater {
        model: mineScene.facilities
        delegate: Item {
            required property var modelData
            property var projected: root.facilityLayout[modelData.id] || {sx:-100,sy:-100,shown:false}
            x:projected.sx;y:projected.sy-19;width:projected.w || 130;height:21;visible:projected.shown && root.distance<mineScene.sceneRadius*1.6
            Rectangle {anchors.fill:parent;radius:4;color:"#db102b37";border.color:"#667b87"}
            Rectangle {x:5;y:7;width:6;height:6;radius:3;color:parent.modelData.color}
            Text {x:16;anchors.verticalCenter:parent.verticalCenter;text:root.cameraMode==="yard" && parent.modelData.yardSlot!==undefined ?
                    "工位 "+parent.modelData.yardSlot : parent.modelData.label;color:"#ecf0ec";font.pixelSize:10}
        }
    }
    Repeater {
        model: mineScene.trafficMarkers
        delegate: Rectangle {
            id: trafficMarker
            required property var modelData
            property var point: {
                root.projectionTick
                return view.mapFrom3DScene(Qt.vector3d(modelData.x,modelData.y,modelData.z))
            }
            x: point.x-width/2
            y: point.y+4
            width: trafficText.implicitWidth+14
            height: 20
            radius: 4
            visible: !root.inspectEquipment && point.z>0 && x>6 && x<root.width-width-6 && y>86 && y<root.height-36
            color: modelData.caption ? modelData.color : (modelData.queue_ab+modelData.queue_ba>0 ? "#ec704619" : "#dd203d51")
            border.color: modelData.caption ? "#c3cbbe" : (modelData.queue_ab+modelData.queue_ba>0 ? "#e8af5e" : "#6f9db6")
            Text {
                id: trafficText
                anchors.centerIn: parent
                text: trafficMarker.modelData.caption || ("单车道 · "+trafficMarker.modelData.direction+" "+trafficMarker.modelData.inside+" 在内"
                      +(trafficMarker.modelData.queue_ab+trafficMarker.modelData.queue_ba>0 ?
                        " · AB "+trafficMarker.modelData.queue_ab+" / BA "+trafficMarker.modelData.queue_ba+" 等待" : ""))
                color: "#fff1d8"
                font.pixelSize: 10
            }
        }
    }
    Repeater {
        model: mineScene.vehicles
        delegate: Item {
            id: tag
            required property var modelData
            property var projected: root.labelLayout[modelData.id] || {sx:-100,sy:-100,shown:false}
            property var badge: root.trafficBadge(modelData.trafficKind)
            x: projected.sx-width/2; y: projected.sy-height
            width: badge.label ? 122 : 47; height: 24
            visible: (root.showLabels || mineScene.selectedId===modelData.id) && projected.shown
            Rectangle {
                anchors.fill: parent; radius: 3;color: tag.badge.fill;border.color: mineScene.selectedId===modelData.id ? "#ffeead" : tag.badge.edge
                Text { anchors.top: parent.top;anchors.horizontalCenter: parent.horizontalCenter;text: tag.modelData.id+(tag.badge.label ? " · "+tag.badge.label : "");color: "#f2f7fb";font.pixelSize: 10 }
                Rectangle { x:4;y:17;width:parent.width-8;height:3;color:"#526176"
                    Rectangle { width:parent.width*Math.max(0,Math.min(100,tag.modelData.soc))/100;height:3;color:tag.modelData.soc<25 ? "#ff806c" : "#71d5a6" }
                }
            }
            // Labels are visual only. The common input surface handles both
            // selection and dragging so a label cannot steal the map gesture.
        }
    }
    Connections {
        target: mineScene
        function onVehiclesChanged() { root.selectedTruck=null;for(let t of mineScene.vehicleSnapshot) if(t.id===mineScene.selectedId)root.selectedTruck=t }
        function onSelectionChanged() { root.selectedTruck=null;for(let t of mineScene.vehicleSnapshot) if(t.id===mineScene.selectedId)root.selectedTruck=t }
    }
    Rectangle {
        x:14;y:14;width:291;height:76;radius:7;color:"#ed0d2834";border.color:"#395563"
        Rectangle {x:0;y:14;width:4;height:48;radius:2;color:"#38d7b7"}
        Text { x:14;y:9;text:root.cameraMode==="yard" ? "换电场    /    工位总览" : "矿区运行    /    班次回放";color:"#7ce6d1";font.pixelSize:12;font.bold:true }
        Row {
            x:14;y:32;spacing:12
            Repeater {
                model:[["车辆",mineScene.fleetSummary.total],["重载",mineScene.fleetSummary.loaded],["SOC < 25%",mineScene.fleetSummary.low]]
                delegate:Row {
                    required property var modelData
                    spacing:6
                    Text {text:parent.modelData[0];font.pixelSize:11;color:"#bdd0d7";y:6}
                    Text {text:parent.modelData[1];font.pixelSize:18;font.bold:true;color:"#ffffff"}
                }
            }
        }
        Text {x:14;y:56;text:root.socColors ? "电量    红 <25%     黄 <50%     绿 ≥50%" : "车身标识    黄 · 空载      橙 · 重载";font.pixelSize:11;color:"#a4bbca"}
    }
    Rectangle {
        visible:mineScene.selectedFacility.id !== undefined
        anchors.right:parent.right;anchors.top:parent.top;anchors.margins:14;width:260;height:mineScene.selectedFacility.full===undefined ? 130 : 158;radius:8;color:"#ed0d2834";border.color:"#378c91"
        Text { anchors.fill:parent;anchors.margins:14;color:"#e6f1fb";font.pixelSize:13;wrapMode:Text.Wrap
            text: (mineScene.selectedFacility.label || "")+"\n"+(mineScene.selectedFacility.id || "")+"\n当前服务 "+(mineScene.selectedFacility.service || 0)+"  ·  排队 "+(mineScene.selectedFacility.queue || 0)
                  +(mineScene.selectedFacility.full===undefined ? "\n在途车辆 "+(mineScene.selectedFacility.inbound || 0) :
                    "\n可换满电电池 "+mineScene.selectedFacility.full+" 块\n下块充满 "+(mineScene.selectedFacility.next_ready_min<0 ? "—" : mineScene.selectedFacility.next_ready_min.toFixed(1)+" min"))
                  +(mineScene.selectedFacility.displaced>=0 ? "\n累计微移 "+mineScene.selectedFacility.displaced.toFixed(1)+" m"
                    +(mineScene.selectedFacility.relocating ? " · 移位中 / 暂停装载" : " · 当前铲位") : "\n按当前回放时刻重建")
        }
    }
    Rectangle {
        property var unit:root.selectedTruck
        visible:unit!==null && ["loading","dumping","unloading","swapping"].indexOf(unit.state)>=0
        anchors.horizontalCenter:parent.horizontalCenter;anchors.bottom:parent.bottom;anchors.bottomMargin:18
        width:285;height:54;radius:6;color:"#ed0d2834"
        Text {x:14;y:8;font.pixelSize:13;color:"#e9f8f6";text:parent.unit ? parent.unit.id+"    "+parent.unit.location+"    "+parent.unit.stateLabel+"    "+Math.round(100*(parent.unit.phase || 0))+"%" : ""}
        Rectangle { x:14;y:34;width:257;height:5;radius:2;color:"#396073"
            Rectangle {width:parent.width*(root.selectedTruck ? (root.selectedTruck.phase || 0) : 0);height:5;radius:2;color:"#49ddba"}
        }
    }
    Rectangle {
        anchors.left:parent.left;anchors.bottom:parent.bottom;anchors.margins:14;width:300;height:28;radius:5;color:"#d4192a3f"
        Text { anchors.centerIn:parent;text:"左键："+(root.navigationMode==="pan" ? "平移" : "旋转")+"   ·   中/右键：平移   ·   滚轮：缩放";font.pixelSize:11;color:"#c2d7e7" }
    }
    Rectangle {
        anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:16;width:54;height:54;radius:27;color:"#ed0d2834";border.color:"#5b7993"
        Text { anchors.centerIn:parent;text:"N ↑";rotation:-root.yaw;color:"#b9e7ee";font.pixelSize:15;font.bold:true }
    }
    Rectangle {
        visible: root.selectedTruck !== null
        anchors.right:parent.right;anchors.top:parent.top;anchors.margins:14;width:245;height:126;radius:6;color:"#ed0d2834";border.color:"#378c91"
        Text { anchors.fill:parent;anchors.margins:12;color:"#e6f1fb";font.pixelSize:13;wrapMode:Text.Wrap
            text: root.selectedTruck ? root.selectedTruck.id+"   SOC "+root.selectedTruck.soc.toFixed(2)+"%\n"+root.selectedTruck.stateLabel
                +(typeof root.selectedTruck.speed_kmh==="number" ? "  "+root.selectedTruck.speed_kmh.toFixed(1)+" km/h" : "")
                +"\n任务："+root.selectedTruck.task+"\n位置 / 目标："+root.selectedTruck.location : ""
        }
    }
}
