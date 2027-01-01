<Qucs Schematic 0.0.19>
<Properties>
  <View=-20,-60,1500,1200,1,0,0>
  <Grid=10,10,1>
  <DataSet=format_test.dat>
  <DataDisplay=format_test.dpl>
  <OpenDisplay=0>
  <Script=format_test.m>
  <RunScript=0>
  <showFrame=0>
</Properties>
<Symbol>
</Symbol>
<Components>
  <Pac P1 1 100 330 -95 -26 0 1 "1" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 100 360 0 0 0 0>
  <MLIN MS1 1 160 260 -26 15 0 0 "Subst1" 0 "1.1 mm" 1 "8 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MTEE MS2 1 250 260 -26 75 0 2 "Subst1" 0 "1.1 mm" 1 "1.1 mm" 1 "40 mil" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0 "showNumbers" 0>
  <MLIN MS3 1 250 180 15 -26 0 1 "Subst1" 0 "40 mil" 1 "5 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MOPEN MS4 1 250 100 15 -12 0 1 "Subst1" 0 "40 mil" 1 "Hammerstad" 0 "Kirschning" 0 "Kirschning" 0>
  <MLIN MS5 1 340 260 -26 15 0 0 "Subst1" 0 "1.1 mm" 1 "6 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MTEE MS6 1 430 260 -26 -95 0 0 "Subst1" 0 "1.1 mm" 1 "1.1 mm" 1 "0.6 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0 "showNumbers" 0>
  <MLIN MS7 1 430 340 15 -26 0 1 "Subst1" 0 "0.6 mm" 1 "4 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MVIA MS8 1 450 390 20 0 0 0 "Subst1" 0 "0.3 mm" 1 "26.85" 0>
  <MLIN MS9 1 520 260 -26 15 0 0 "Subst1" 0 "1.1 mm" 1 "3 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MSTEP MS10 1 610 260 -26 -109 1 0 "Subst1" 0 "1.1 mm" 1 "60 mil" 1 "Hammerstad" 0 "Kirschning" 0>
  <MLIN MS11 1 700 260 -26 15 0 0 "Subst1" 0 "60 mil" 1 "9 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <Pac P2 1 820 330 18 -26 0 1 "2" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 820 360 0 0 0 0>
  <SUBST Subst1 1 130 640 -30 24 0 0 "3.66" 1 "0.508 mm" 1 "35 um" 1 "0.0037" 1 "1.72e-08" 1 "1.5e-07" 1>
  <.SP SP1 1 300 610 0 61 0 0 "lin" 1 "0.5 GHz" 1 "12 GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>
  <Eqn Eqn1 1 560 630 -31 16 0 0 "dB_S11=dB(S[1,1])" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
</Components>
<Wires>
  <100 260 100 300 "" 0 0 0 "">
  <100 260 130 260 "" 0 0 0 "">
  <190 260 220 260 "" 0 0 0 "">
  <250 210 250 230 "" 0 0 0 "">
  <250 130 250 150 "" 0 0 0 "">
  <280 260 310 260 "" 0 0 0 "">
  <370 260 400 260 "" 0 0 0 "">
  <430 290 430 310 "" 0 0 0 "">
  <430 370 430 390 "" 0 0 0 "">
  <460 260 490 260 "" 0 0 0 "">
  <550 260 580 260 "" 0 0 0 "">
  <640 260 670 260 "" 0 0 0 "">
  <820 260 820 300 "" 0 0 0 "">
  <730 260 820 260 "" 0 0 0 "">
</Wires>
<Diagrams>
  <Rect 780 870 480 300 3 #c0c0c0 1 00 0 5e+08 1.15e+09 1.2e+10 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">
	<"dB_S11" #0000ff 2 3 0 0 0>
	<"dB_S21" #ff0000 2 3 0 0 0>
  </Rect>
</Diagrams>
<Paintings>
  <Text 90 -40 12 #000000 0 "Format test, RO4350B 0.508 mm: no circuit of any use\nIf a program mirrors it, mixes up mm and mil, exchanges the ports or loses the via, it shows.\nThe shorted stub is 0.6 mm wide and 4 mm long, the open one 40 mil and 5 mm.">
</Paintings>
