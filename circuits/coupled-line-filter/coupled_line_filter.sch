<Qucs Schematic 0.0.19>
<Properties>
  <View=-20,-60,1500,1200,1,0,0>
  <Grid=10,10,1>
  <DataSet=coupled_line_filter.dat>
  <DataDisplay=coupled_line_filter.dpl>
  <OpenDisplay=0>
  <Script=coupled_line_filter.m>
  <RunScript=0>
  <showFrame=0>
</Properties>
<Symbol>
</Symbol>
<Components>
  <Pac P1 1 100 330 -95 -26 0 1 "1" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 100 360 0 0 0 0>
  <MLIN MS1 1 160 260 -26 15 0 0 "Subst1" 0 "1.112 mm" 1 "5 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MSTEP MS2 1 250 260 -26 -109 1 0 "Subst1" 0 "1.112 mm" 1 "0.9086 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MCOUPLED MS3 1 420 290 -10 37 0 0 "Subst1" 0 "0.9086 mm" 1 "7.6011 mm" 1 "0.1278 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS4 1 450 230 15 -32 0 1 "Subst1" 0 "0.9086 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS5 1 390 350 -55 -10 0 3 "Subst1" 0 "0.9086 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MSTEP MS6 1 510 320 -26 -109 1 0 "Subst1" 0 "0.9086 mm" 1 "1.087 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MCOUPLED MS7 1 680 350 -10 37 0 0 "Subst1" 0 "1.087 mm" 1 "7.4595 mm" 1 "0.8858 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS8 1 710 290 15 -32 0 1 "Subst1" 0 "1.087 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS9 1 650 410 -55 -10 0 3 "Subst1" 0 "1.087 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MSTEP MS10 1 770 380 -26 -109 1 0 "Subst1" 0 "1.087 mm" 1 "1.087 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MCOUPLED MS11 1 940 410 -10 37 0 0 "Subst1" 0 "1.087 mm" 1 "7.4595 mm" 1 "0.8858 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS12 1 970 350 15 -32 0 1 "Subst1" 0 "1.087 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS13 1 910 470 -55 -10 0 3 "Subst1" 0 "1.087 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MSTEP MS14 1 1030 440 -26 -109 1 0 "Subst1" 0 "1.087 mm" 1 "0.9086 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MCOUPLED MS15 1 1200 470 -10 37 0 0 "Subst1" 0 "0.9086 mm" 1 "7.6011 mm" 1 "0.1278 mm" 1 "Kirschning" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS16 1 1230 410 15 -32 0 1 "Subst1" 0 "0.9086 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MOPEN MS17 1 1170 530 -55 -10 0 3 "Subst1" 0 "0.9086 mm" 0 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MSTEP MS18 1 1290 500 -26 -109 1 0 "Subst1" 0 "0.9086 mm" 1 "1.112 mm" 1 "Hammerstad" 0 "Kirschning" 0>
  <MLIN MS19 1 1380 500 -26 15 0 0 "Subst1" 0 "1.112 mm" 1 "5 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <Pac P2 1 1500 570 18 -26 0 1 "2" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 1500 600 0 0 0 0>
  <SUBST Subst1 1 130 720 -30 24 0 0 "3.66" 1 "0.508 mm" 1 "35 um" 1 "0.0037" 1 "1.72e-08" 1 "1.5e-07" 1>
  <.SP SP1 1 300 690 0 61 0 0 "lin" 1 "3 GHz" 1 "9 GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>
  <Eqn Eqn1 1 560 710 -31 16 0 0 "dB_S11=dB(S[1,1])" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
</Components>
<Wires>
  <100 260 100 300 "" 0 0 0 "">
  <100 260 130 260 "" 0 0 0 "">
  <190 260 220 260 "" 0 0 0 "">
  <280 260 310 260 "" 0 0 0 "">
  <310 260 390 260 "" 0 0 0 "">
  <450 320 480 320 "" 0 0 0 "">
  <540 320 570 320 "" 0 0 0 "">
  <570 320 650 320 "" 0 0 0 "">
  <710 380 740 380 "" 0 0 0 "">
  <800 380 830 380 "" 0 0 0 "">
  <830 380 910 380 "" 0 0 0 "">
  <970 440 1000 440 "" 0 0 0 "">
  <1060 440 1090 440 "" 0 0 0 "">
  <1090 440 1170 440 "" 0 0 0 "">
  <1230 500 1260 500 "" 0 0 0 "">
  <1320 500 1350 500 "" 0 0 0 "">
  <1500 500 1500 540 "" 0 0 0 "">
  <1410 500 1500 500 "" 0 0 0 "">
</Wires>
<Diagrams>
  <Rect 780 950 480 300 3 #c0c0c0 1 00 0 3e+09 6e+08 9e+09 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">
	<"dB_S11" #0000ff 2 3 0 0 0>
	<"dB_S21" #ff0000 2 3 0 0 0>
  </Rect>
</Diagrams>
<Paintings>
  <Text 90 -40 12 #000000 0 "Edge-coupled band-pass filter, 5.8 GHz, RO4350B 0.508 mm\nThree half-wave resonators, 0.1 dB Chebyshev, designed for 6 % bandwidth.">
</Paintings>
