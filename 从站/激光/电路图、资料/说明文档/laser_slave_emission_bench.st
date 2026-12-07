(* IFOV DB25 laser slave - disconnected-laser bench example, 2026-11-11.
   Create the FB and MAIN separately. Split declaration/implementation in IDE.
   This file has not been compiled in TwinCAT or verified on hardware.
   Values are digital test settings, not validated laser operating parameters.
   Drive xLinkReady from actual OP/WKC/process-data validity diagnostics.
*)

FUNCTION_BLOCK FB_LaserEmissionBench
VAR_INPUT
    xLinkReady   : BOOL;
    xBenchPermit : BOOL;
    xStart       : BOOL;
    xStop        : BOOL;
    xReset       : BOOL;
    uiStatus     : UINT;
    uiTestPower  : UINT := 100;
END_VAR
VAR_OUTPUT
    uiDuty       : UINT;
    uiSegment    : UINT;
    uiSequence   : UINT;
    uiFlags      : UINT;
    byState      : BYTE := 0;
    xFault       : BOOL;
END_VAR
VAR
    rtStart      : R_TRIG;
    rtReset      : R_TRIG;
    tPrepare     : TON;
    tMark        : TON;
    tResetWait   : TON;
    xSlaveFault  : BOOL;
END_VAR

rtStart(CLK := xStart);
rtReset(CLK := xReset);
xSlaveFault := (uiStatus AND UINT#16#0300) <> UINT#0;

(* Live request only: no stored MARK output between state updates. *)
uiDuty := 0;
uiSegment := 0;
uiFlags := 0;

(* Loss of permission, link, or a stop cancels a running test.
   A reset handshake may ignore the slave fault bits while clearing them. *)
IF NOT xLinkReady THEN
    byState := 40;
ELSIF (byState <> 10) AND xSlaveFault THEN
    byState := 40;
ELSIF xStop OR NOT xBenchPermit THEN
    IF (byState = 20) OR (byState = 30) THEN
        byState := 0;
    END_IF;
END_IF;

(* Reset never starts a test. A fresh Start edge is needed afterwards. *)
IF rtReset.Q AND xLinkReady AND NOT xStart THEN
    byState := 10;
END_IF;

tPrepare(IN := byState = 20, PT := T#15MS);
tMark(IN := byState = 30, PT := T#100MS);
tResetWait(IN := byState = 10, PT := T#1S);

CASE byState OF
    0:  (* idle *)
        IF rtStart.Q AND NOT xReset AND xBenchPermit
           AND xLinkReady AND NOT xStop AND NOT xSlaveFault THEN
            byState := 20;
        END_IF;

    10: (* no emission request and RUN=0 during reset handshake *)
        uiFlags := UINT#16#8000;
        IF tResetWait.Q THEN
            byState := 40;
        ELSIF NOT xSlaveFault THEN
            byState := 0;
        END_IF;

    20: (* pre-arm MO and frequency while PA remains off *)
        uiFlags := UINT#16#0200;
        IF tPrepare.Q THEN
            byState := 30;
        END_IF;

    30: (* one timed MARK command for waveform inspection only *)
        uiFlags := UINT#16#0301;
        uiSegment := 1;
        uiDuty := MIN(uiTestPower, UINT#1000);
        IF tMark.Q THEN
            byState := 0;
            uiDuty := 0;
            uiSegment := 0;
            uiFlags := 0;
        END_IF;

    40: (* latched fault: only a manual reset can leave this state *)
        uiDuty := 0;
        uiSegment := 0;
        uiFlags := 0;
ELSE
    byState := 40;
END_CASE;

(* Apply stop/permissive gating again to the actual output image. *)
IF NOT xLinkReady OR xStop OR NOT xBenchPermit OR (byState = 40) THEN
    uiDuty := 0;
    uiSegment := 0;
    (* Preserve only a reset command; never RUN or a laser request.
       This also preserves the last handshake frame after state 10 -> 0. *)
    uiFlags := uiFlags AND UINT#16#8000;
    IF NOT xLinkReady OR (byState = 40) THEN
        uiFlags := 0;
    END_IF;
END_IF;

(* Explicit wrap avoids relying on a project-specific overflow setting. *)
IF uiSequence = UINT#65535 THEN
    uiSequence := 0;
ELSE
    uiSequence := uiSequence + UINT#1;
END_IF;
xFault := (byState = 40);
END_FUNCTION_BLOCK

(* Create the following as a separate PROGRAM MAIN. Link each UINT individually
   to the matching ESI entry. A 1 ms task is a suggested bench configuration.
   Link readiness is intentionally FALSE until actual diagnostics are wired.
*)
PROGRAM MAIN
VAR
    qDuty       AT %Q* : UINT;
    qSegment    AT %Q* : UINT;
    qSequence   AT %Q* : UINT;
    qFlags      AT %Q* : UINT;
    iStatus     AT %I* : UINT;
    iSequence   AT %I* : UINT;
    iCounter    AT %I* : UINT;
    xLinkReady   : BOOL := FALSE;
    xBenchPermit : BOOL := FALSE;
    xStart       : BOOL := FALSE;
    xStop        : BOOL := FALSE;
    xReset       : BOOL := FALSE;
    uiTestPower  : UINT := 100;
    fbBench      : FB_LaserEmissionBench;
END_VAR

fbBench(
    xLinkReady := xLinkReady,
    xBenchPermit := xBenchPermit,
    xStart := xStart,
    xStop := xStop,
    xReset := xReset,
    uiStatus := iStatus,
    uiTestPower := uiTestPower
);
qDuty := fbBench.uiDuty;
qSegment := fbBench.uiSegment;
qSequence := fbBench.uiSequence;
qFlags := fbBench.uiFlags;
END_PROGRAM
