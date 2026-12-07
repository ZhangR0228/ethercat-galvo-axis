{attribute 'pack_mode' := '1'}
TYPE ST_IFOV_HmiStatus :
STRUCT
    udiMagic : UDINT;
    uiVersion : UINT;
    uiMode : UINT;
    udiOwnerSession : UDINT;
    udiAckSession : UDINT;
    udiAckCommand : UDINT;
    uiResult : UINT;
    uiGateReject : UINT;
    udiFlags : UDINT;
    udiScan : UDINT;
    uiCoordinatorState : UINT;
    uiCoordinatorFault : UINT;
    uiLaserState : UINT;
    uiLaserFault : UINT;
    udiNcError : UDINT;
    udiPointCount : UDINT;
    udiPointIndex : UDINT;
    udiLoadError : UDINT;
    uiPreflightError : UINT;
    uiAxisEcState : UINT;
    uiGalvoEcState : UINT;
    uiLaserEcState : UINT;
    uiGalvoStatus : UINT;
    uiGalvoAck : UINT;
    uiGalvoFrames : UINT;
    uiLaserStatus : UINT;
    uiLaserAck : UINT;
    uiLaserFrames : UINT;
    lrAxisPos : LREAL;
    lrAxisVel : LREAL;
    lrGalvoX : LREAL;
    lrGalvoY : LREAL;
    lrAxisMin : LREAL;
    lrAxisMax : LREAL;
    lrAxisVmax : LREAL;
    uiPower : UINT;
    uiPulseRemainingMs : UINT;
    udiLaserPointCount : UDINT;
    udiCapabilities : UDINT;
    udiLaserInhibit : UDINT;
    uiPulseState : UINT; // 0 idle,10 active,20 complete,30 aborted,90 invalid duration
    uiPulseDurationMs : UINT;
    udiWorkspaceFlags : UDINT; // bit0 origin,1 field,2 capture ready,3 edit ready,4 inside,5 command settled,6 directions confirmed
    udiWorkspaceRevision : UDINT;
    lrAxisOrigin, lrGalvoOriginX, lrGalvoOriginY : LREAL;
    lrWorkXMin, lrWorkYMin, lrWorkXMax, lrWorkYMax : LREAL;
    lrWorkX, lrWorkY : LREAL;
    lrGalvoMinX, lrGalvoMaxX, lrGalvoMinY, lrGalvoMaxY : LREAL;
    iAxisDirection, iGalvoDirectionX, iGalvoDirectionY : INT;
END_STRUCT
END_TYPE
