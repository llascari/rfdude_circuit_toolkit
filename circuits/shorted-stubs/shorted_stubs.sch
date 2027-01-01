<Qucs Schematic 0.0.19>
<Properties>
  <View=-20,-60,1500,1200,1,0,0>
  <Grid=10,10,1>
  <DataSet=shorted_stubs.dat>
  <DataDisplay=shorted_stubs.dpl>
  <OpenDisplay=0>
  <Script=shorted_stubs.m>
  <RunScript=0>
  <showFrame=0>
</Properties>
<Symbol>
</Symbol>
<Components>
  <Pac P1 1 100 330 -95 -26 0 1 "1" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 100 360 0 0 0 0>
  <MLIN MS1 1 160 260 -26 15 0 0 "Subst1" 0 "1.112 mm" 1 "8 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MTEE MS2 1 250 260 -26 -95 0 0 "Subst1" 0 "1.112 mm" 1 "1.112 mm" 1 "Ws" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0 "showNumbers" 0>
  <MLIN MS3 1 250 340 15 -26 0 1 "Subst1" 0 "Ws" 1 "Ls" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MVIA MS4 1 270 390 20 0 0 0 "Subst1" 0 "D" 1 "26.85" 0>
  <MLIN MS5 1 340 260 -26 15 0 0 "Subst1" 0 "1.112 mm" 1 "4.4334 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MTEE MS6 1 430 260 -26 75 0 2 "Subst1" 0 "1.112 mm" 1 "1.112 mm" 1 "Ws" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0 "showNumbers" 0>
  <MLIN MS7 1 430 180 15 -26 0 1 "Subst1" 0 "Ws" 1 "Ls" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MVIA MS8 1 450 130 20 0 0 0 "Subst1" 0 "D" 1 "26.85" 0>
  <MLIN MS9 1 520 260 -26 15 0 0 "Subst1" 0 "1.112 mm" 1 "8 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <Pac P2 1 640 330 18 -26 0 1 "2" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 640 360 0 0 0 0>
  <SUBST Subst1 1 130 640 -30 24 0 0 "3.66" 1 "0.508 mm" 1 "35 um" 1 "0.0037" 1 "1.72e-08" 1 "1.5e-07" 1>
  <.SP SP1 1 300 610 0 61 0 0 "lin" 1 "7 GHz" 1 "13 GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>
  <Eqn Eqn1 1 560 630 -31 16 0 0 "dB_S11=dB(S[1,1])" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
  <Eqn Sizes 1 820 630 -31 16 0 0 "Ws=1.112e-3" 1 "Ls=8.167e-3" 1 "D=0.3e-3" 1 "no" 0>
</Components>
<Wires>
  <100 260 100 300 "" 0 0 0 "">
  <100 260 130 260 "" 0 0 0 "">
  <190 260 220 260 "" 0 0 0 "">
  <250 290 250 310 "" 0 0 0 "">
  <250 370 250 390 "" 0 0 0 "">
  <280 260 310 260 "" 0 0 0 "">
  <370 260 400 260 "" 0 0 0 "">
  <430 210 430 230 "" 0 0 0 "">
  <430 130 430 150 "" 0 0 0 "">
  <460 260 490 260 "" 0 0 0 "">
  <640 260 640 300 "" 0 0 0 "">
  <550 260 640 260 "" 0 0 0 "">
</Wires>
<Diagrams>
  <Rect 780 870 480 300 3 #c0c0c0 1 00 0 7e+09 6e+08 1.3e+10 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">
	<"dB_S11" #0000ff 2 3 0 0 0>
	<"dB_S21" #ff0000 2 3 0 0 0>
  </Rect>
</Diagrams>
<Paintings>
  <Text 90 -40 12 #000000 0 "Two shorted stubs on opposite sides, 10 GHz, RO4350B 0.508 mm\nHalf a wave long with a via at the end: each shorts the line at about 10 GHz.\nMade to see what the position of the holes does.">
</Paintings>
