<Qucs Schematic 0.0.19>
<Properties>
  <View=-20,-60,1500,1200,1,0,0>
  <Grid=10,10,1>
  <DataSet=filter_29ghz.dat>
  <DataDisplay=filter_29ghz.dpl>
  <OpenDisplay=0>
  <Script=filter_29ghz.m>
  <RunScript=0>
  <showFrame=0>
</Properties>
<Symbol>
</Symbol>
<Components>
  <Pac P1 1 100 330 -95 -26 0 1 "1" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 100 360 0 0 0 0>
  <MLIN MS1 1 160 260 -26 15 0 0 "Subst1" 0 "0.75 mm" 1 "1.5 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MSTEP MS2 1 250 260 -26 -109 1 0 "Subst1" 0 "0.75 mm" 1 "0.275 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MLIN MS3 1 340 260 -26 15 0 0 "Subst1" 0 "0.275 mm" 1 "0.25 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MCOUPLED MS4 1 510 290 -10 37 0 0 "Subst1" 0 "0.275 mm" 1 "1.85 mm" 1 "0.125 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS5 1 540 230 15 -32 0 1 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS6 1 480 350 -55 -10 0 3 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MCOUPLED MS7 1 680 350 -10 37 0 0 "Subst1" 0 "0.275 mm" 1 "1.85 mm" 1 "0.35 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS8 1 710 290 15 -32 0 1 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS9 1 650 410 -55 -10 0 3 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MCOUPLED MS10 1 850 410 -10 37 0 0 "Subst1" 0 "0.275 mm" 1 "1.85 mm" 1 "0.35 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS11 1 880 350 15 -32 0 1 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS12 1 820 470 -55 -10 0 3 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MCOUPLED MS13 1 1020 470 -10 37 0 0 "Subst1" 0 "0.275 mm" 1 "1.85 mm" 1 "0.125 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS14 1 1050 410 15 -32 0 1 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS15 1 990 530 -55 -10 0 3 "Subst1" 0 "0.275 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MLIN MS16 1 1110 500 -26 15 0 0 "Subst1" 0 "0.275 mm" 1 "0.25 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MSTEP MS17 1 1200 500 -26 -109 1 0 "Subst1" 0 "0.275 mm" 1 "0.75 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MLIN MS18 1 1290 500 -26 15 0 0 "Subst1" 0 "0.75 mm" 1 "1.5 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <Pac P2 1 1410 570 18 -26 0 1 "2" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 1410 600 0 0 0 0>
  <SUBST Subst1 1 130 720 -30 24 0 0 "2.2" 1 "0.254 mm" 1 "18 um" 1 "0.0009" 1 "1.72e-08" 1 "1.5e-07" 1>
  <.SP SP1 1 300 690 0 61 0 0 "lin" 1 "22 GHz" 1 "36 GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>
  <Eqn Eqn1 1 560 710 -31 16 0 0 "dB_S11=dB(S[1,1])" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
</Components>
<Wires>
  <100 260 100 300 "" 0 0 0 "">
  <100 260 130 260 "" 0 0 0 "">
  <190 260 220 260 "" 0 0 0 "">
  <280 260 310 260 "" 0 0 0 "">
  <370 260 400 260 "" 0 0 0 "">
  <400 260 480 260 "" 0 0 0 "">
  <540 320 570 320 "" 0 0 0 "">
  <570 320 650 320 "" 0 0 0 "">
  <710 380 740 380 "" 0 0 0 "">
  <740 380 820 380 "" 0 0 0 "">
  <880 440 910 440 "" 0 0 0 "">
  <910 440 990 440 "" 0 0 0 "">
  <1050 500 1080 500 "" 0 0 0 "">
  <1140 500 1170 500 "" 0 0 0 "">
  <1230 500 1260 500 "" 0 0 0 "">
  <1410 500 1410 540 "" 0 0 0 "">
  <1320 500 1410 500 "" 0 0 0 "">
</Wires>
<Diagrams>
  <Rect 780 950 480 300 3 #c0c0c0 1 00 0 2.2e+10 1.4e+09 3.6e+10 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">
	<"dB_S11" #0000ff 2 3 0 0 0>
	<"dB_S21" #ff0000 2 3 0 0 0>
  </Rect>
</Diagrams>
<Paintings>
  <Text 90 -40 12 #000000 0 "29 GHz edge-coupled band-pass filter, RT/duroid 5880 0.254 mm\nFrom the 2013 tolerance talk on rfdude.com. A short narrow line replaces the taper of the original.">
</Paintings>
