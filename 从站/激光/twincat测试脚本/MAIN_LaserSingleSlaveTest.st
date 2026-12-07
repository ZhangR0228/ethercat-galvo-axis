PROGRAM MAIN_LaserSingleSlaveTest
VAR
    // Link the seven UINTs individually to the matching current ESI entries.
    qDuty       AT %Q* : UINT;
    qSegment    AT %Q* : UINT;
    qSequence   AT %Q* : UINT;
    qFlags      AT %Q* : UINT;
    iStatus     AT %I* : UINT;
    iAck        AT %I* : UINT;
    iCounter    AT %I* : UINT;

    // Link exact bit sizes shown in the actual TwinCAT I/O diagnostics.
    wMasterDevState AT %I* : WORD;
    xFrameWcInvalid AT %I* : BOOL;
    xSlaveWcInvalid AT %I* : BOOL;
    // Keep FALSE until the above three diagnostics are physically linked.
    xDiagnosticsLinked : BOOL := FALSE;

    // Non-retained commissioning controls. No automatic start or restart.
    xPermit         : BOOL := FALSE;
    xStart          : BOOL := FALSE;
    xStop           : BOOL := FALSE;
    xReset          : BOOL := FALSE;
    uiPowerSet      : UINT := 0;
    uiRepeatSet     : UINT := 1;
    udiPrepareMsSet : UDINT := 15;
    udiOnMsSet      : UDINT := 100;
    udiBlankMsSet   : UDINT := 100;
    xIoValid        : BOOL;
    ulNow100ns      : ULINT;
    fbLaser         : FB_LaserSingleSlaveTest;
END_VAR

// IMPLEMENTATION_START
// Add Tc2_System. F_GetSystemTime is the current time at this call, in 100 ns.
// F_GetTaskTime instead reports the scheduled task-start time; do not confuse
// its meaning with a measurement of the actual call-to-call interval.
ulNow100ns := F_GetSystemTime();
xIoValid := xDiagnosticsLinked AND (wMasterDevState = WORD#0)
    AND NOT xFrameWcInvalid AND NOT xSlaveWcInvalid;

fbLaser(
    xIoValid := xIoValid,
    xPermit := xPermit,
    xStart := xStart,
    xStop := xStop,
    xReset := xReset,
    uiStatus := iStatus,
    uiAck := iAck,
    uiCounter := iCounter,
    ulNow100ns := ulNow100ns,
    uiPowerSet := uiPowerSet,
    uiRepeatSet := uiRepeatSet,
    udiPrepareMsSet := udiPrepareMsSet,
    udiOnMsSet := udiOnMsSet,
    udiBlankMsSet := udiBlankMsSet
);

qDuty := fbLaser.uiDuty;
qSegment := fbLaser.uiSegment;
qSequence := fbLaser.uiSequence;
qFlags := fbLaser.uiFlags;
END_PROGRAM
