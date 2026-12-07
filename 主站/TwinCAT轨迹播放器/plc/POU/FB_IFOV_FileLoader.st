FUNCTION_BLOCK FB_IFOV_FileLoader
VAR_INPUT
    xExecute : BOOL;
    xAllowed : BOOL; // same-task owner grants writes only outside playback
    sFile : STRING(255);
END_VAR
VAR_IN_OUT
    aPoints : ARRAY[0..16383] OF ST_IFOV_Point;
END_VAR
VAR_OUTPUT
    stHeader : ST_IFOV_Header;
    xReady, xBusy, xError : BOOL;
    udiError, udiLoaded : UDINT;
    udiLaserPoints, udiFirstLaser, udiLastLaser : UDINT;
END_VAR
VAR
    fbOpen : FB_FileOpen;
    fbRead : FB_FileRead;
    fbClose : FB_FileClose;
    hFile : UINT;
    uiState : UINT;
    xPrev, xEdge, xAnyLaser, xOpenPending : BOOL;
    sLockedFile : STRING(255);
    pRead : PVOID;
    pBytes : POINTER TO BYTE;
    udiReadBytes, udiChunkPoints, udiChunkBytes, udiChunkCrc, udiCheck : UDINT;
    dwCrc : DWORD;
    byTrailing : BYTE;
    i, j : UDINT;
END_VAR
// IMPLEMENTATION_START
xEdge := xExecute AND NOT xPrev;
xPrev := xExecute;
IF xEdge AND NOT xBusy THEN
    IF NOT xAllowed OR (LEN(sFile) = 0) THEN
        xError := TRUE; udiError := UDINT#1; xReady := FALSE;
    ELSE
        xReady := FALSE; xError := FALSE; udiError := UDINT#0;
        sLockedFile := sFile; udiLoaded := UDINT#0; udiCheck := UDINT#0;
        dwCrc := DWORD#16#FFFFFFFF; xAnyLaser := FALSE;
        udiLaserPoints := UDINT#0;
        udiFirstLaser := UDINT#4294967295; udiLastLaser := UDINT#4294967295;
        uiState := UINT#10;
    END_IF;
END_IF;

pRead := ADR(stHeader); udiReadBytes := SIZEOF(stHeader);
IF (uiState = UINT#40) OR (uiState = UINT#41) THEN
    pRead := ADR(aPoints[udiLoaded]);
    udiReadBytes := udiChunkPoints * UDINT#48;
ELSIF (uiState = UINT#60) OR (uiState = UINT#61) THEN
    pRead := ADR(byTrailing); udiReadBytes := UDINT#1;
END_IF;
IF uiState = UINT#10 THEN xOpenPending := TRUE; END_IF;
fbOpen(sNetId := '', sPathName := sLockedFile, nMode := FOPEN_MODEREAD OR FOPEN_MODEBINARY,
       ePath := PATH_GENERIC, bExecute := uiState = UINT#10, tTimeout := T#2S);
fbRead(sNetId := '', hFile := hFile, pReadBuff := pRead, cbReadLen := udiReadBytes,
       bExecute := (uiState = UINT#20) OR (uiState = UINT#40) OR (uiState = UINT#60), tTimeout := T#2S);
fbClose(sNetId := '', hFile := hFile, bExecute := uiState = UINT#80, tTimeout := T#2S);

CASE uiState OF
    0: ;
    10: uiState := UINT#11;
    11:
        IF NOT fbOpen.bBusy THEN
            xOpenPending := FALSE;
            IF fbOpen.bError THEN
                udiError := fbOpen.nErrId; xError := TRUE; uiState := UINT#100;
            ELSE
                hFile := fbOpen.hFile; uiState := UINT#20;
            END_IF;
        END_IF;
    20: uiState := UINT#21;
    21:
        IF NOT fbRead.bBusy THEN
            IF fbRead.bError OR (fbRead.cbRead <> UDINT#32) THEN
                udiError := UDINT#2; xError := TRUE; uiState := UINT#79;
            ELSE
                uiState := UINT#30;
            END_IF;
        END_IF;
    30:
        IF (SIZEOF(stHeader) <> UDINT#32) OR (SIZEOF(aPoints[0]) <> UDINT#48)
           OR (stHeader.dwMagic <> DWORD#16#564F4649) OR (stHeader.uiVersion <> UINT#1)
           OR (stHeader.uiHeaderBytes <> UINT#32) OR (stHeader.uiPointBytes <> UINT#48)
           OR (stHeader.uiFlags > UINT#1) OR (stHeader.udiJobId = UDINT#0)
           OR (stHeader.udiCount < UDINT#2) OR (stHeader.udiCount > UDINT#16384)
           OR (stHeader.udiCycleUs <> UDINT#1000) THEN
            udiError := UDINT#3; xError := TRUE; uiState := UINT#79;
        ELSIF stHeader.udiPayload <> stHeader.udiCount * UDINT#48 THEN
            // Count is bounded before multiplication; plain OR need not short-circuit.
            udiError := UDINT#3; xError := TRUE; uiState := UINT#79;
        ELSE
            udiChunkPoints := MIN(UDINT#32, stHeader.udiCount - udiLoaded);
            uiState := UINT#40;
        END_IF;
    40: uiState := UINT#41;
    41:
        IF NOT fbRead.bBusy THEN
            IF fbRead.bError OR (fbRead.cbRead <> udiChunkPoints * UDINT#48) THEN
                udiError := UDINT#4; xError := TRUE; uiState := UINT#79;
            ELSE
                udiChunkBytes := fbRead.cbRead; udiChunkCrc := UDINT#0;
                uiState := UINT#50;
            END_IF;
        END_IF;
    50:
        // At most 256 bytes of CRC per scan; the motion player is not active.
        pBytes := ADR(aPoints[udiLoaded]);
        FOR j := 1 TO 256 DO
            IF udiChunkCrc < udiChunkBytes THEN
                dwCrc := F_IFOV_Crc32Byte(dwState := dwCrc, byValue := pBytes[udiChunkCrc]);
                udiChunkCrc := udiChunkCrc + UDINT#1;
            END_IF;
        END_FOR;
        IF udiChunkCrc = udiChunkBytes THEN
            udiLoaded := udiLoaded + udiChunkPoints;
            IF udiLoaded = stHeader.udiCount THEN
                IF (dwCrc XOR DWORD#16#FFFFFFFF) <> stHeader.dwPayloadCrc THEN
                    udiError := UDINT#5; xError := TRUE; uiState := UINT#79;
                ELSE
                    uiState := UINT#55;
                END_IF;
            ELSE
                udiChunkPoints := MIN(UDINT#32, stHeader.udiCount - udiLoaded);
                uiState := UINT#40;
            END_IF;
        END_IF;
    55:
        FOR j := 1 TO 16 DO
            IF (udiCheck < stHeader.udiCount) AND NOT xError THEN
                i := udiCheck;
                IF NOT ((ABS(aPoints[i].lrAxisPos) <= LREAL#1000000.0)
                   AND (ABS(aPoints[i].lrAxisVel) <= LREAL#1000000.0)
                   AND (ABS(aPoints[i].lrAxisAcc) <= LREAL#1000000.0)
                   AND (ABS(aPoints[i].lrGalvoX) <= LREAL#1000000.0)
                   AND (ABS(aPoints[i].lrGalvoY) <= LREAL#1000000.0))
                   OR (aPoints[i].udiIndex <> i) OR (aPoints[i].usValid <> USINT#1)
                   OR (aPoints[i].usLaser > USINT#1)
                   OR ((aPoints[i].usLaser = USINT#1) AND (aPoints[i].uiSegment = UINT#0))
                   OR ((aPoints[i].usLaser = USINT#0) AND (aPoints[i].uiSegment <> UINT#0)) THEN
                    udiError := UDINT#6; xError := TRUE;
                END_IF;
                IF (i = UDINT#0) OR ((i + UDINT#1) = stHeader.udiCount) THEN
                    IF (aPoints[i].usLaser <> USINT#0) OR (ABS(aPoints[i].lrAxisVel) > LREAL#0.01) THEN
                        udiError := UDINT#7; xError := TRUE;
                    END_IF;
                END_IF;
                IF aPoints[i].usLaser = USINT#1 THEN
                    IF NOT xAnyLaser THEN udiFirstLaser := i; END_IF;
                    xAnyLaser := TRUE; udiLastLaser := i;
                    udiLaserPoints := udiLaserPoints + UDINT#1;
                END_IF;
                udiCheck := udiCheck + UDINT#1;
            END_IF;
        END_FOR;
        IF xError THEN
            uiState := UINT#79;
        ELSIF udiCheck = stHeader.udiCount THEN
            IF xAnyLaser <> ((stHeader.uiFlags AND UINT#1) <> UINT#0) THEN
                udiError := UDINT#8; xError := TRUE; uiState := UINT#79;
            ELSE
                uiState := UINT#60;
            END_IF;
        END_IF;
    60: uiState := UINT#61;
    61:
        IF NOT fbRead.bBusy THEN
            IF fbRead.bError OR (fbRead.cbRead <> UDINT#0) THEN
                udiError := UDINT#9; xError := TRUE;
            END_IF;
            uiState := UINT#79;
        END_IF;
    79:
        IF NOT fbRead.bBusy AND NOT fbOpen.bBusy THEN
            // Cancellation may arrive while Open is in flight. Recover its
            // completed handle before Close instead of abandoning the handle.
            IF xOpenPending THEN
                IF NOT fbOpen.bError THEN hFile := fbOpen.hFile; END_IF;
                xOpenPending := FALSE;
            END_IF;
            IF hFile <> UINT#0 THEN uiState := UINT#80; ELSE uiState := UINT#100; END_IF;
        END_IF;
    80: uiState := UINT#81;
    81:
        IF NOT fbClose.bBusy THEN
            IF fbClose.bError THEN udiError := fbClose.nErrId; xError := TRUE; END_IF;
            hFile := UINT#0; uiState := UINT#100;
        END_IF;
    100:
        xReady := NOT xError;
        uiState := UINT#0;
ELSE
    udiError := UDINT#10; xError := TRUE; uiState := UINT#79;
END_CASE;
IF (uiState <> UINT#0) AND (uiState <> UINT#79) AND (uiState <> UINT#80)
   AND (uiState <> UINT#81) AND (uiState <> UINT#100) AND NOT xAllowed THEN
    udiError := UDINT#11; xError := TRUE; xReady := FALSE; uiState := UINT#79;
END_IF;
xBusy := uiState <> UINT#0;
END_FUNCTION_BLOCK
