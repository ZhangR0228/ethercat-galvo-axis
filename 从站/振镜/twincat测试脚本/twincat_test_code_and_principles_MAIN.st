PROGRAM MAIN
VAR
    // Link these seven variables to the original galvo PDOs.
    nX       AT %Q* : INT;
    nY       AT %Q* : INT;
    nSeq     AT %Q* : UINT;
    nControl AT %Q* : UINT;
    nStatus  AT %I* : UINT;
    nAck     AT %I* : UINT;
    nFrames  AT %I* : UINT;

    // Link to this slave's diagnostics; confirm actual bit sizes.
    bWcInvalid AT %I* : BOOL;
    nEcState   AT %I* : UINT;
    bDiagLinked : BOOL := FALSE;

    // Online controls; do not RETAIN these variables.
    bEnable : BOOL := FALSE;
    bReset  : BOOL := FALSE;
    nMode   : UINT := 0; // 0=center, 1=manual, 2=triangle X
    nXSet   : INT := 0;
    nYSet   : INT := 0;
    bFault  : BOOL := FALSE;
    nFault  : UINT := 0;

    bBusOK, bAckChanged, bFrameChanged : BOOL;
    bReady, bDrive, bDrivePrev : BOOL;
    bResetPrev : BOOL;
    nAckPrev, nFramesPrev : UINT;
    nTri : INT := 0;
    nDir : INT := 1;
    nDivider : UINT := 0;
    fbAckTimeout : TON;
    fbQualify    : TON;
    fbFrameTimeout : TON;
END_VAR

// Implementation: paste below into the MAIN implementation pane.
// Add Tc2_Standard. Call MAIN from a 1 ms PLC task.
bBusOK := bDiagLinked AND NOT bWcInvalid
          AND (nEcState = UINT#8);
bAckChanged := nAck <> nAckPrev;
bFrameChanged := nFrames <> nFramesPrev;

// Every TON instance is called exactly once on every PLC cycle.
fbAckTimeout(IN := bBusOK AND NOT bAckChanged,
             PT := T#100MS);
fbQualify(IN := bBusOK AND NOT fbAckTimeout.Q,
          PT := T#200MS);
bReady := fbQualify.Q AND NOT fbAckTimeout.Q;
fbFrameTimeout(IN := bDrivePrev AND NOT bFrameChanged,
               PT := T#250MS);

// A rising reset request only clears faults while disabled.
IF bReset AND NOT bResetPrev AND NOT bEnable AND bBusOK THEN
    bFault := FALSE;
    nFault := UINT#0;
END_IF;

IF bEnable AND NOT bFault THEN
    IF NOT bBusOK THEN
        bFault := TRUE;
        nFault := UINT#1; // Link / WcState / OP invalid
    ELSIF NOT bReady THEN
        bFault := TRUE;
        nFault := UINT#2; // Ack timeout or not qualified yet
    ELSIF nMode > UINT#2 THEN
        bFault := TRUE;
        nFault := UINT#3; // Unsupported mode
    ELSIF fbFrameTimeout.Q THEN
        bFault := TRUE;
        nFault := UINT#4; // No completed XY2 burst observed
    ELSIF bDrivePrev AND
          ((UINT_TO_WORD(nStatus) AND WORD#16#0002)
            <> WORD#0) THEN
        bFault := TRUE;
        nFault := UINT#5; // Local STALE / DMA error indication
    END_IF;
END_IF;

bDrive := bEnable AND bReady AND bBusOK AND NOT bFault;
IF bDrive THEN
    CASE nMode OF
        0:
            nX := INT#0;
            nY := INT#0;
        1:
            nX := LIMIT(INT#-100, nXSet, INT#100);
            nY := LIMIT(INT#-100, nYSet, INT#100);
        2:
            // One code step per 10 cycles: period about 4 s.
            IF nDivider >= UINT#9 THEN
                nDivider := UINT#0;
                nTri := nTri + nDir;
                IF nTri >= INT#100 THEN
                    nDir := INT#-1;
                ELSIF nTri <= INT#-100 THEN
                    nDir := INT#1;
                END_IF;
            ELSE
                nDivider := nDivider + UINT#1;
            END_IF;
            nX := nTri;
            nY := INT#0;
    END_CASE;
    nControl := UINT#1;
ELSE
    nControl := UINT#0;
    nX := INT#0;
    nY := INT#0;
    nTri := INT#0;
    nDir := INT#1;
    nDivider := UINT#0;
END_IF;

// New sequence even when disabled: verifies the application path.
IF nSeq = UINT#65535 THEN
    nSeq := UINT#0;
ELSE
    nSeq := nSeq + UINT#1;
END_IF;
nAckPrev := nAck;
nFramesPrev := nFrames;
bDrivePrev := bDrive;
bResetPrev := bReset;
