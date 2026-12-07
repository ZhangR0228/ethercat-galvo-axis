FUNCTION_BLOCK FB_IFOV_NcAdapter
VAR_INPUT
    xManualEnable, xManualReset : BOOL;
    xPositioning, xExternalRequest, xFeed, xSetpointActive, xStop : BOOL;
    lrFirstPosition, lrFinalPosition, lrPosition, lrVelocity, lrAcceleration : LREAL;
    lrPositioningV, lrPositioningA, lrStopDeceleration : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    xPowered, xAtStart, xStandstill, xExternalEnabled, xError : BOOL;
    xStopBusy : BOOL;
    udiError : UDINT;
    lrActualPosition : LREAL;
END_VAR
VAR
    fbPower : MC_Power;
    fbReset : MC_Reset;
    fbPosition : MC_MoveAbsolute;
    fbEnable : MC_ExtSetPointGenEnable;
    fbDisable : MC_ExtSetPointGenDisable;
    fbStop : MC_Stop;
    nDirection : DINT := 1;
    nFeedDirection : DINT;
    xSetpointActivePrev : BOOL;
    xKeepPower, xStopping : BOOL;
    xFeedResult : BOOL;
END_VAR
// IMPLEMENTATION_START
// This is an NC adapter template, not a direct CSP PDO writer. Commission the
// external-generator/MC_Stop handover on the target TwinCAT version, laser off.
Axis.ReadStatus();
xStandstill := Axis.Status.StandStill;
xExternalEnabled := Axis.Status.ExtSetPointGenEnabled;
lrActualPosition := Axis.NcToPlc.ActPos;
xStopping := xStop OR (NOT xManualEnable AND NOT xStandstill AND xKeepPower);
IF xManualEnable THEN xKeepPower := TRUE; END_IF;
IF NOT xManualEnable AND xStandstill THEN xKeepPower := FALSE; END_IF;
fbPower(Axis := Axis, Enable := xKeepPower, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbReset(Axis := Axis, Execute := xManualReset AND xStandstill AND NOT xExternalEnabled);
fbPosition(Axis := Axis, Execute := xPositioning AND NOT xStopping AND NOT xExternalEnabled,
           Position := lrFirstPosition, Velocity := lrPositioningV,
           Acceleration := lrPositioningA, Deceleration := lrPositioningA, Jerk := 0.0);
IF lrVelocity > LREAL#0.000000001 THEN nDirection := DINT#1;
ELSIF lrVelocity < LREAL#-0.000000001 THEN nDirection := DINT#-1;
END_IF;
// Keep direction nonzero throughout the planned points, including zero-speed
// points. After the last point retain it for one additional cycle, then set it
// to zero so NC can leave the external moving state and report standstill.
IF xSetpointActive OR xSetpointActivePrev THEN nFeedDirection := nDirection;
ELSE nFeedDirection := DINT#0;
END_IF;
xSetpointActivePrev := xSetpointActive;
// MC_ExtSetPointGenFeed returns FALSE by definition; do not treat it as failure.
IF xFeed OR xExternalRequest OR xExternalEnabled THEN
    xFeedResult := MC_ExtSetPointGenFeed(Axis := Axis, Position := lrPosition,
        Velocity := lrVelocity, Acceleration := lrAcceleration, Direction := nFeedDirection);
END_IF;
fbEnable(Axis := Axis, Execute := xExternalRequest AND NOT xStopping,
         Position := lrFinalPosition, PositionType := POSITIONTYPE_ABSOLUTE);
fbDisable(Axis := Axis, Execute := xExternalEnabled AND (NOT xExternalRequest OR xStopping));
fbStop(Axis := Axis, Execute := xStopping, Deceleration := lrStopDeceleration, Jerk := 0.0);
xPowered := fbPower.Status;
xAtStart := fbPosition.Done;
xStopBusy := fbStop.Busy;
xError := Axis.Status.Error OR fbPower.Error OR fbReset.Error OR fbPosition.Error
    OR fbEnable.Error OR fbDisable.Error OR fbStop.Error;
udiError := UDINT#0;
IF fbPower.Error THEN udiError := fbPower.ErrorID;
ELSIF fbReset.Error THEN udiError := fbReset.ErrorID;
ELSIF fbPosition.Error THEN udiError := fbPosition.ErrorID;
ELSIF fbEnable.Error THEN udiError := fbEnable.ErrorID;
ELSIF fbDisable.Error THEN udiError := fbDisable.ErrorID;
ELSIF fbStop.Error THEN udiError := fbStop.ErrorID;
END_IF;
END_FUNCTION_BLOCK
