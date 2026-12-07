"""Run one locally authorized isolated laser-board pulse through IFOV PLC."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import queue
import sys
import time

sys.path.insert(0, str(Path.cwd() / "IFOV_Console_Optimized"))
from ifov_console.ads import AdsTransport
from ifov_console.controller import Controller
from ifov_console.isolated_signals import read_snapshot, zero_output
from ifov_console.unified_runtime import MODE_FIELDS, verify_unified_profile


def station_sample(ads, observations):
    status = ads.read_status()
    ec, y = status.ethercat, status.axis_y
    if ec is None or y is None:
        raise RuntimeError("四站或 Y 轴回读不完整")
    states = [status.uiAxisEcState, y.uiEcState, status.uiGalvoEcState, status.uiLaserEcState]
    bad_wc = [ec.x_wc_invalid, ec.y_wc_invalid, ec.galvo_wc_invalid, ec.laser_wc_invalid]
    positions = [status.lrAxisPos, y.lrPosition]
    speeds = [status.lrAxisVel, y.lrVelocity]
    words = [int.from_bytes(raw, "little") for raw in ads._read_sum([
        ("GVL_IFOV.uiDriveXStatusWord", 2), ("GVL_IFOV.uiDriveYStatusWord", 2)
    ])]
    observations.append({"time": datetime.now().astimezone().isoformat(), "scan": status.udiScan,
                         "state_xy_gl": states, "master": ec.dev_state, "wc_invalid": bad_wc,
                         "drive_status_xy": words, "position_xy": positions, "speed_xy": speeds})
    if states != [8] * 4 or ec.dev_state or any(bad_wc):
        raise RuntimeError(f"四站通信异常。状态 {states}，WcInvalid {bad_wc}")
    if (any(word & 4 for word in words) or any(status.has(bit) for bit in (5, 6, 7, 13))
            or y.has(1) or y.has(2) or not all(math.isfinite(v) and abs(v) <= .01 for v in speeds)):
        raise RuntimeError("两轴禁能或停稳条件不满足")


def read_mode(ads):
    raw = ads._read_sum([(symbol, size) for _, symbol, size in MODE_FIELDS])
    return {key: int.from_bytes(value, "little") for (key, _, _), value in zip(MODE_FIELDS, raw)}


def idle_snapshot(snapshot, mode):
    return (zero_output(snapshot) and not snapshot["owner"] and not snapshot["mode"]
            and not mode["actual_mode"] and not mode["owner"] and not mode["switching"])


def wait_for(label, predicate, limit, control, ads, observations):
    until = time.monotonic() + limit
    while time.monotonic() < until:
        while True:
            try:
                kind, value = control.events.get_nowait()
            except queue.Empty:
                break
            if kind in ("error", "disconnected"):
                raise RuntimeError(str(value or "ADS 控制连接关闭"))
            if kind == "runtime_mode" and value.get("error"):
                raise RuntimeError(str(value["error"]))
        station_sample(ads, observations)
        if predicate():
            return
        time.sleep(.12)
    raise TimeoutError(label)


def summarize(result):
    rows = result["samples"]
    marked = [i for i, row in enumerate(rows) if row["duty"] == 200 and row["flags"] & 0x0100]
    interval = None
    if marked and marked[-1] + 1 < len(rows):
        interval = (rows[marked[-1] + 1]["time_ns"] - rows[marked[0]]["time_ns"]) / 1e9
    return {"request": result["request_id"], "protocol_pass": result["successful"],
            "samples": result["count"], "power_permille": result["latched_power_permille"],
            "marked_samples": len(marked), "mark_duration_s": interval,
            "firmware_emitting_samples": result.get("reported_on_samples"),
            "mean_cycle_us": result.get("actual_cycle_mean_us"),
            "min_cycle_us": result.get("actual_cycle_min_us"),
            "max_cycle_us": result.get("actual_cycle_max_us"),
            "failed_checks": [k for k, passed in result["checks"].items() if not passed]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated-board-confirmed", action="store_true")
    if not parser.parse_args().isolated_board_confirmed:
        parser.error("本次启动须有激光器断电且激光器端 DB25 断开的现场确认")

    started = datetime.now().astimezone()
    control, ads = Controller(), AdsTransport("", 851)
    observations, errors = [], []
    before = final = final_mode = result = None
    release_confirmed = False
    try:
        ads.connect()
        verify_unified_profile(ads)
        station_sample(ads, observations)
        before = read_snapshot(ads)
        if not idle_snapshot(before, read_mode(ads)) or (before["slave_status"] & 0x31F) != 3:
            raise RuntimeError("PLC 尚未处于已释放的待机零输出状态")
        print("初检通过。四站 OP、两轴禁能、激光板给定为零。")
        control.connect("ads", "", 851)
        wait_for("等待本机统一 PLC 会话超时",
                 lambda: control.connected and control.unified and control.target_is_local,
                 6, control, ads, observations)
        control.request_runtime_mode("isolated", isolation_confirmed=True)
        wait_for("等待 PLC 确认隔离模式超时",
                 lambda: control.runtime_mode == "isolated" and not control.mode_switching
                 and control.signals.connected, 6, control, ads, observations)
        print("PLC 已确认隔离模式。提交一次 200‰、5 秒测试。")
        control.signals.start_pulse(power_permille=200)
        wait_for("等待本次测试结果超时",
                 lambda: control.signals.last_result is not None and not control.signals.busy,
                 19, control, ads, observations)
    except (Exception, KeyboardInterrupt) as exc:
        errors.append(str(exc) or "操作已取消")
    finally:
        if control.thread is not None:
            control.disconnect()
            control.thread.join(8)
            if control.thread.is_alive():
                errors.append("未确认控制会话退出")
        result = control.signals.last_result
        if ads.local_port:
            try:
                station_sample(ads, observations)
                final, final_mode = read_snapshot(ads), read_mode(ads)
                release_confirmed = idle_snapshot(final, final_mode) and (final["slave_status"] & 0x31F) == 3
                if not release_confirmed:
                    errors.append("结束后未确认待机及关光回读")
            except Exception as exc:
                errors.append(f"结束核对失败 {exc}")
            finally:
                ads.close()

    if result is None:
        summary = None
        errors.append("没有本次测试回读")
    else:
        if result["request_id"] is None or result["request_id"] == before["completed_id"]:
            errors.append("测试回读编号未更新")
        if not result["successful"]:
            errors.append(result["error"] or "PDO 检查未通过")
        summary = summarize(result)
        print(json.dumps(summary, ensure_ascii=False))
    if final is not None:
        print("结束回读", {k: final[k] for k in
                       ("completed_id", "state", "error", "duty", "flags", "segment", "slave_status")})
    if observations:
        print("四站采样", len(observations), "首末轴位置",
              observations[0]["position_xy"], observations[-1]["position_xy"])
    path = Path("IFOV_4slave/测试记录") / f"隔离激光板_20pct_5s_{started:%Y%m%d_%H%M%S_%f}.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump({"start": started.isoformat(), "end": datetime.now().astimezone().isoformat(),
                   "isolation_attested_by_operator": True, "summary": summary, "result": result,
                   "stations": observations, "final": final, "final_mode": final_mode,
                   "idle_zero_output_confirmed": release_confirmed, "errors": errors},
                  stream, ensure_ascii=False)
    print("已保存", path.resolve())
    if errors:
        print("测试失败", "，".join(errors))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())

