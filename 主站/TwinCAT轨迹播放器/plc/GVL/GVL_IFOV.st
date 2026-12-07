{attribute 'qualified_only'}
VAR_GLOBAL
    // Link one AXIS_REF to the NC long axis. All NC engineering units are mm.
    Axis : AXIS_REF;
    stConfig : ST_IFOV_Config;
    stActiveConfig : ST_IFOV_Config;
    aPoints : ARRAY[0..16383] OF ST_IFOV_Point;

    // Non-retained operator requests. Nothing starts automatically.
    sJobFile : STRING(255) := 'E:\IFOV\agent\jobs\sample.ifov'; // target-local ASCII path
    xLoad, xValidate, xStart, xStop, xReset : BOOL := FALSE;
    xAxisEnable, xAxisReset, xMotionPermit : BOOL := FALSE;
    xLaserMode, xLaserPermit : BOOL := FALSE;
    uiPowerSet : UINT := 0;
    xDiagnosticsLinked, xProtocol8Verified, xTaskPhasingVerified : BOOL := FALSE;
    xLaserInterlockLinked, xLaserTimingVerified : BOOL := FALSE;
    xLaserHeartbeatProtectionVerified : BOOL := FALSE;

    // Map exact types to actual EtherCAT diagnostics and an independent permit.
    wMasterDevState AT %I* : WORD;
    xGalvoWcInvalid AT %I* : BOOL;
    xLaserWcInvalid AT %I* : BOOL;
    xAxisWcInvalid AT %I* : BOOL;
    uiGalvoEcState AT %I* : UINT;
    uiLaserEcState AT %I* : UINT;
    uiAxisEcState AT %I* : UINT;
    xLaserHardwarePermit AT %I* : BOOL;

    // Original galvo 8-byte Rx / 6-byte Tx. NOT the 12-byte compensation ESI.
    qGalvoX AT %Q* : INT;
    qGalvoY AT %Q* : INT;
    qGalvoSequence AT %Q* : UINT;
    qGalvoFlags AT %Q* : UINT;
    iGalvoStatus AT %I* : UINT;
    iGalvoAck AT %I* : UINT;
    iGalvoFrames AT %I* : UINT;

    // Laser 8-byte Rx / 6-byte Tx.
    qLaserDuty AT %Q* : UINT;
    qLaserSegment AT %Q* : UINT;
    qLaserSequence AT %Q* : UINT;
    qLaserFlags AT %Q* : UINT;
    iLaserStatus AT %I* : UINT;
    iLaserAck AT %I* : UINT;
    iLaserFrames AT %I* : UINT;

    // Read-only operational diagnostics; link to HMI / Scope as needed.
    uiState, uiFault, uiLaserState, uiLaserFault : UINT;
    xJobReady, xPreflightOk, xBusy, xDone, xAborted : BOOL;
    udiPointCount, udiCurrentPoint, udiLoadError : UDINT;
    xPlannedLaser, xCommandedLaser : BOOL;
    xLoadBusy, xPreflightBusy, xPreflightError : BOOL;
    uiPreflightError, uiPlayerError : UINT;
    udiBadPoint, udiNcError : UDINT;
    xBusQualified, xGalvoQualified, xEffectiveLaserPermit : BOOL;
    xLaserOffConfirmed, xNcPowered, xExternalEnabled : BOOL;
    xLoadAllowed : BOOL;
    udiLaserPointCount, udiFirstLaserIndex, udiLastLaserIndex : UDINT;
    // Preview reads the frozen buffer only; it never commands motion or light.
    udiPreviewIndex : UDINT := 3000;
    stPreview : ST_IFOV_Point;
    xPreviewValid : BOOL;
END_VAR
