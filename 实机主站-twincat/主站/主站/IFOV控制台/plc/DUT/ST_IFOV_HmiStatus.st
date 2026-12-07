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
END_STRUCT
END_TYPE
