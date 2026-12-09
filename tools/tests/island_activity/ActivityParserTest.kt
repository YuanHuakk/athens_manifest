import com.android.systemui.axdynamicbar.data.source.DomesticActivityParser as Parser
import com.android.systemui.axdynamicbar.data.source.HyperOsFocusNotificationParser as Focus
import com.android.systemui.axdynamicbar.data.source.HyperOsFocusSources
import com.android.systemui.axdynamicbar.model.LiveActivity
import com.android.systemui.axdynamicbar.model.LiveActivity.Kind
import com.android.systemui.axdynamicbar.model.LiveActivity.Phase

fun main() {
    var assertions = 0
    fun expect(value: Boolean, name: String) {
        check(value) { name }
        assertions++
    }
    val turn = Parser.Input("com.autonavi.minimap", "高德地图", "100米后右转，预计10分钟后到达目的地", ongoing = true)
    val route = Parser.parse(turn)!!
    expect(route.kind == Kind.NAVIGATION, "AMap navigation")
    expect(route.phase == Phase.ACTIVE, "Future arrival must not finish navigation")
    expect(route.compactText == "100米后右转", "Show the next maneuver, including the published distance")
    expect(route.maneuver?.instruction == "右转" && route.maneuver.distance == "100米", "Split turn and distance across the cutout")
    expect(route.compactFallbackText == "右转", "Preserve the turn when space is limited")
    val appNameOnly = turn.copy(text = "", shortText = "高德地图")
    expect(Parser.parse(appNameOnly) == null, "An ongoing app name is not a navigation status")
    expect(Parser.parseStructured(appNameOnly, Kind.NAVIGATION, confirmed = false) == null, "A map label with no source evidence is not an activity")
    val ongoingNavigation = appNameOnly.copy(category = "navigation")
    val typedRoute = Parser.parse(ongoingNavigation)
    expect(typedRoute?.kind == Kind.NAVIGATION && typedRoute.phase == Phase.ACTIVE, "Explicit ongoing navigation stays visible without recognized text")
    expect(typedRoute?.compactText == "" && typedRoute.maneuver == null, "No invented turn or distance for an ongoing route")
    expect(Parser.parse(ongoingNavigation.copy(ongoing = false)) == null, "Navigation category alone does not establish an ongoing session")
    val cycling = Parser.parse(ongoingNavigation.copy(
        title = "高德地图为您导航",
        text = "正在为您骑行导航",
        shortText = "",
    ))
    expect(cycling?.compactText == "骑行导航" && cycling.compactFallbackText == "骑行", "Real AMap cycling notification keeps its navigation mode")
    expect(Parser.parse(turn.copy(text = "正在为您导航"))?.compactText == "正在为您导航", "A reported navigation phase works without a maneuver")
    expect(Parser.parse(turn.copy(text = "前方100米后禁止右转")) == null, "A prohibited turn is not an instruction")
    expect(Parser.parse(turn.copy(packageName = "com.baidu.BaiduMap"))?.kind == Kind.NAVIGATION, "Baidu navigation")
    expect(Parser.parse(turn.copy(packageName = "com.tencent.map"))?.kind == Kind.NAVIGATION, "Tencent navigation")
    expect(Parser.parse(turn.copy(packageName = "unrelated.app")) == null, "Package identity required")
    expect(Parser.parse(turn.copy(ongoing = false)) == null, "Old non-ongoing route is not live")
    expect(Parser.parse(turn.copy(groupSummary = true)) == null, "No group summary duplicate")
    expect(Parser.parse(turn.copy(media = true)) == null, "Media stays on MediaSession")
    expect(Parser.parse(turn.copy(text = "导航已结束"))?.phase == Phase.COMPLETED, "Navigation completes")
    val ride = Parser.Input("com.sdu.didi.psnger", "滴滴出行", "司机已到达，请前往上车地点")
    expect(Parser.parse(ride)?.kind == Kind.RIDE, "Ride update need not be ongoing")
    expect(Parser.parse(ride)?.compactFallbackText == "已到达", "Preserve the arrival state in a narrow chip")
    expect(Parser.parse(ride.copy(text = "行程已取消"))?.phase == Phase.CANCELLED, "Ride cancelled")
    expect(Parser.parse(ride.copy(text = "行程已结束"))?.phase == Phase.COMPLETED, "Ride completed")
    val order = Parser.Input("com.sankuai.meituan.takeoutnew", "外卖订单", "骑手正在配送，预计12:30送达")
    expect(Parser.parse(order)?.kind == Kind.DELIVERY, "Meituan delivery")
    expect(Parser.parse(order)?.compactText == "预计12:30送达", "ETA copied from published text")
    expect(Parser.parse(order)?.compactFallbackText == "配送中", "Use the published stage when ETA does not fit")
    expect(Parser.parse(order.copy(packageName = "me.ele"))?.kind == Kind.DELIVERY, "Eleme delivery")
    expect(Parser.parse(order.copy(packageName = "com.sankuai.meituan"))?.kind == Kind.DELIVERY, "Meituan main app")
    val meituanPickupPush = Parser.Input(
        "com.sankuai.meituan",
        title = "骑手已成功取到商品",
        text = "您的商品已从商家取到，将尽快为您送达。",
    )
    val meituanPickup = Parser.parse(meituanPickupPush)
    expect(meituanPickup?.kind == Kind.DELIVERY && meituanPickup.phase == Phase.ACTIVE, "Captured Meituan pickup push enters the island")
    expect(meituanPickup?.compactFallbackText == "已取货", "Captured pickup has a short status for the island")
    expect(
        Parser.parse(meituanPickupPush.copy(title = "骑手已取到餐品"))?.compactFallbackText == "已取餐",
        "The same pickup wording works for meals",
    )
    expect(Parser.parse(meituanPickupPush.copy(packageName = "unrelated.app")) == null, "Pickup push still requires a supported app")
    expect(Parser.parse(meituanPickupPush.copy(title = "下单后骑手将取到商品", text = "领取外卖红包")) == null, "A future pickup does not start an activity")
    expect(Parser.parse(meituanPickupPush.copy(title = "骑手给您发送了消息", text = "您好")) == null, "Captured rider chat is not an order update")
    expect(Parser.parse(order.copy(text = "订单已完成"))?.phase == Phase.COMPLETED, "Delivery completed")
    expect(Parser.parse(order.copy(text = "订单已取消"))?.phase == Phase.CANCELLED, "Delivery cancelled")
    expect(Parser.parse(order.copy(text = "您已取消订单"))?.phase == Phase.CANCELLED, "Cancellation word order")
    expect(Parser.parse(order.copy(text = "今日外卖红包，立即领取")) == null, "Marketing is not delivery")
    expect(Parser.parse(order.copy(text = "预计30分钟送达，新用户领券")) == null, "A generic ETA does not establish an order")
    expect(Parser.parse(order.copy(text = "为您推荐附近美食", ongoing = true)) == null, "Foreground app alone is not delivery")
    val progress = Parser.Input("a.downloader", "下载文件", ongoing = true, progress = 30, progressMax = 100)
    expect(Parser.parse(progress)?.progress == .3f, "Standard progress fraction")
    expect(Parser.parse(progress.copy(progress = 150))?.progress == 1f, "Clamp progress")
    expect(Parser.parse(progress.copy(progress = 100))?.phase == Phase.COMPLETED, "Progress completes")
    expect(Parser.parse(progress.copy(progressMax = 0)) == null, "Invalid denominator")
    expect(Parser.parse(progress.copy(progress = -1, progressMax = 0, indeterminate = true))?.indeterminate == true, "Indeterminate progress")
    expect(Parser.parse(progress.copy(media = true)) == null, "Music progress is not download")
    expect(Parser.parse(progress.copy(category = "call")) == null, "Call stays on the call path")
    expect(Parser.parse(progress.copy(category = "alarm")) == null, "Alarm stays on the alarm path")
    expect(Parser.parse(turn.copy(shortText = "还需9分钟"))?.compactText == "100米后右转", "A maneuver takes precedence over the route ETA")
    expect(Parser.parse(turn.copy(text = "导航中", shortText = "还需9分钟"))?.compactText == "还需9分钟", "Use route ETA when there is no turn")
    val english = Parser.Input("com.tencent.map", "Navigation", "Turn left in 100m", ongoing = true)
    expect(Parser.parse(english)?.compactText == "Turn left in 100m", "English maneuver and distance")
    expect(Parser.parse(english.copy(text = "Destination in 5min"))?.compactText != "5m", "Minutes are not metres")
    expect(Parser.parse(ride.copy(text = "Driver arriving"))?.phase == Phase.ACTIVE, "English ride")
    expect(Parser.parse(order.copy(text = "Out for delivery"))?.phase == Phase.ACTIVE, "English delivery")
    expect(
        Parser.parse(Parser.Input("a.downloader", "下载", progress = 1, progressMax = 10)) == null,
        "Non-ongoing progress stays with the generic path",
    )
    expect(
        Parser.parse(turn.copy(ongoing = false, category = "navigation"))?.kind == Kind.NAVIGATION,
        "Navigation category identifies a live route",
    )
    val focusOrder = Focus.parse(
        """{
            "param_v2": {
                "sequence": 12,
                "iconTextInfo": {"title": "外卖进度", "content": "已经取餐"},
                "progressInfo": {"progress": 42},
                "param_island": {
                    "islandProperty": 1,
                    "islandTimeout": 90,
                    "bigIslandArea": {"imageTextInfoRight": {"textInfo": {"title": "还需 8 分钟"}}}
                }
            }
        }""",
        null,
    )!!
    expect(focusOrder.title == "外卖进度" && focusOrder.text == "已经取餐", "Focus card text")
    expect(focusOrder.compactText == "还需 8 分钟", "Explicit island text")
    expect(focusOrder.requestsIsland, "A 406 island template is explicit activity evidence")
    expect(focusOrder.progress == .42f, "Focus progress percentage")
    expect(focusOrder.sequence == 12L && focusOrder.timeoutSeconds == 90, "Focus revision and timeout")
    val legacy = Focus.parse("""{"ticker":"接驾中","progress":20,"progressCount":80}""", null)!!
    expect(legacy.compactText == "接驾中" && legacy.progress == .25f, "Legacy ticker and progress")
    expect(legacy.requestsIsland, "Legacy focus progress is activity evidence")
    val tickerExtra = Focus.parse("""{"updatable":true,"title":"行程状态"}""", null, "请到约定位置")!!
    expect(tickerExtra.requestsIsland && tickerExtra.compactText == "请到约定位置", "Legacy 406 ticker in notification extras")
    val stockDelivery = Focus.parse(
        """{"protocol":1,"scene":"foodDelivery","title":"订单进度","desc1":"等待商家处理","desc2":"还需 8 分钟","timeout":20}""",
        null,
    )!!
    expect(stockDelivery.requestsIsland, "406 legacy foodDelivery uses the default island without param_island")
    expect(stockDelivery.compactText == "订单进度" && stockDelivery.text == "等待商家处理丨还需 8 分钟", "406 title and description fallback")
    expect(stockDelivery.timeoutSeconds == 1200, "406 focus template timeout is in minutes")
    expect(
        Focus.parse("""{"param_v2":{"baseInfo":{"title":"接驾中"},"timeout":-1,"param_island":{"islandTimeout":90}}}""", null)
            ?.timeoutSeconds == 5,
        "The focus card expires before the island's longer timeout",
    )
    val dismissed = Focus.parse(null, """{"param_island":{"dismissIsland":true},"sequence":7}""")!!
    expect(dismissed.dismiss && dismissed.sequence == 7L, "Custom island dismissal")
    expect(Focus.parse("""{"param_v2":{"cancel":true}}""", null)?.dismiss == true, "Focus cancellation")
    expect(Focus.parse("""{"param_island":{"islandProperty":0}}""", null)?.timeoutSeconds == 5, "Transient island default")
    expect(Focus.parse("{", null) == null, "Malformed focus payload uses fallback")
    expect(Focus.parse("""{"param_v2":[]}""", null) == null, "Wrong payload type uses fallback")
    expect(Focus.parse("""{"param_v2":{"sequence":12}}""", null) == null, "Metadata alone is not display content")
    expect(
        Focus.parse("""{"param_v2":${"[".repeat(6000)}0${"]".repeat(6000)}}""", null) == null,
        "Deep invalid payload uses fallback",
    )
    expect(
        Focus.parse("""{"title":"${"x".repeat(32769)}"}""", null) == null,
        "Oversized payload uses fallback",
    )
    expect(
        Focus.parse("""{"param_v2":{"baseInfo":{"title":42},"hintInfo":{"title":"接驾中"}}}""", null)
            ?.title == "接驾中",
        "Ignore numeric text and keep the published string",
    )
    expect(Parser.focusKind("com.sdu.didi.psnger") == Kind.RIDE, "First-wave ride source")
    expect(Parser.focusKind("com.baidu.BaiduMap") == null, "Legacy navigation retains its own fallback")
    val structured = Parser.parseStructured(
        order.copy(title = "外卖进度", text = "已经取餐", shortText = "还需 8 分钟"),
        Kind.DELIVERY,
        focusOrder.progress,
    )
    expect(structured?.compactText == "还需 8 分钟" && structured.progress == .42f, "Structured delivery bypasses keyword matching")
    expect(structured?.compactFallbackText == "已经取餐", "Preserve the structured order stage")
    expect(
        Parser.parseStructured(order.copy(text = "预计12:30送达"), Kind.DELIVERY)?.compactFallbackText == "12:30",
        "Keep the reported arrival time when it is the only state",
    )
    val focusRoute = Focus.parse(
        """{"param_v2":{"param_island":{"bigIslandArea":{
            "textInfo":{"title":"高德地图"},
            "imageTextInfoRight":{"textInfo":{"content":"300米后左转"}}
        }}}}""",
        null,
    )!!
    expect(focusRoute.islandText.contains("300米后左转"), "Read the full 406 island blocks")
    expect(
        Parser.parseStructured(appNameOnly.copy(islandText = focusRoute.islandText), Kind.NAVIGATION)
            ?.compactText == "300米后左转",
        "A focus app label cannot mask an instruction in another island field",
    )
    expect(
        Parser.parseStructured(appNameOnly.copy(islandText = listOf("300米")), Kind.NAVIGATION)
            ?.compactText == "300米",
        "Use a standalone distance published by the focus island without inventing a turn",
    )
    val knownFocusApps = listOf(
        Triple("com.autonavi.minimap", Kind.NAVIGATION, "高德地图"),
        Triple("com.sdu.didi.psnger", Kind.RIDE, "滴滴出行"),
        Triple("com.sankuai.meituan", Kind.DELIVERY, "美团"),
        Triple("com.sankuai.meituan.takeoutnew", Kind.DELIVERY, "美团外卖"),
        Triple("me.ele", Kind.DELIVERY, "饿了么"),
    )
    for ((pkg, kind, app) in knownFocusApps) {
        val notification = Parser.Input(pkg, title = app, ongoing = true)
        val native = Parser.parseStructured(notification, kind)!!
        expect(native.phase == Phase.ACTIVE && native.compactText.isEmpty(), "$pkg native admission does not depend on words")
        expect(native.withSummary(listOf(app, pkg), app, pkg, "状态").compactText == "状态", "$pkg does not use the app name as a status")

        val focus = Focus.parse(
            """{"param_v2":{"param_island":{"bigIslandArea":{"textInfo":{"title":"请到约定位置"}}}}}""",
            null,
        )!!
        val payload = notification.copy(shortText = focus.compactText, islandText = focus.islandText)
        expect(Parser.focusKind(pkg) == kind && focus.requestsIsland, "$pkg has a supported island source")
        val reported = Parser.parseStructured(payload, kind, confirmed = focus.requestsIsland)!!
        expect(reported.withSummary(focus.islandText, app, pkg, "状态").compactText == "请到约定位置", "$pkg uses an explicit, unfamiliar status")
        expect(Parser.parseStructured(payload, kind, confirmed = false) == null, "$pkg does not promote a bare title or unrelated text")
    }
    val customWithBase = Focus.parse(
        """{"param_v2":{"baseInfo":{"title":"普通通知"}}}""",
        """{"param_island":{"smallIslandArea":{"picInfo":{"type":1}}}}""",
    )!!
    expect(customWithBase.requestsIsland, "A metadata-only standard copy does not mask a valid custom island")
    val ordinaryFocus = Focus.parse("""{"param_v2":{"title":"今日优惠"}}""", null)!!
    expect(!ordinaryFocus.requestsIsland, "Focus metadata without an activity does not request a persistent island")
    expect(HyperOsFocusSources.parameterPackages.size == 31, "All stock parameter sources are registered")
    expect(HyperOsFocusSources.customViewPackages.size == 13, "All stock custom view sources are registered")
    expect("com.cainiao.wireless" in HyperOsFocusSources.parameterPackages, "Cainiao uses the stock data route")
    expect("com.xiaomi.aicr" in HyperOsFocusSources.customViewPackages, "Custom-only sources are tracked separately")
    expect(HyperOsFocusSources.settingForPackage("com.sankuai.meituan.takeoutnew") == "meituan", "Meituan keeps the existing switch")
    expect(HyperOsFocusSources.settingForPackage("com.cainiao.wireless") == "focus_com.cainiao.wireless", "Registered apps get their own switch")
    val cainiao = Parser.Input("com.cainiao.wireless", title = "菜鸟")
    val parcel = Focus.parse(
        """{"param_v2":{"param_island":{"islandPriority":0,"smallIslandArea":{"textInfo":{"title":"请到取件点"}}}}}""",
        null,
    )!!
    expect(parcel.priority == 0 && parcel.compactText == "请到取件点", "Small stock island content and priority")
    expect(Parser.parseFocus(cainiao, parcel)?.kind == Kind.FOCUS, "Structured activity beyond ride, delivery and navigation")
    expect(Parser.parseFocus(cainiao, ordinaryFocus) == null, "An allowlisted package still needs explicit activity data")
    val running = Focus.parse("""{"timerType":-1,"timerWhen":109000,"timerSystemCurrent":100000}""", null)!!
    expect(running.requestsIsland && running.timer?.running == true && running.timer.countsDown, "Legacy running countdown")
    val paused = Focus.parse("""{"param_v2":{"highlightInfo":{"timerInfo":{"timerType":2,"timerWhen":100000,"timerSystemCurrent":109000}}}}""", null)!!
    expect(paused.timer?.running == false && !paused.timer.countsDown, "Paused template stopwatch")
    expect(LiveActivity.FocusTimer(10_000L, true).secondsAt(6_000L) == 4L, "The island countdown uses elapsed time")
    expect(LiveActivity.FocusTimer(1_000L, false, 5_000L).secondsAt(10_000L) == 4L, "A paused island timer remains frozen")
    println("Activity parser: $assertions assertions passed")
}
