<Qucs Schematic 0.0.19>
<Properties>
  <View=-20,-60,1500,1200,1,0,0>
  <Grid=10,10,1>
  <DataSet=line_50ohm.dat>
  <DataDisplay=line_50ohm.dpl>
  <OpenDisplay=0>
  <Script=line_50ohm.m>
  <RunScript=0>
  <showFrame=0>
</Properties>
<Symbol>
</Symbol>
<Components>
  <Pac P1 1 100 330 -95 -26 0 1 "1" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 100 360 0 0 0 0>
  <MLIN MS1 1 160 260 -26 15 0 0 "Subst1" 0 "3.062 mm" 1 "30 mm" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <Pac P2 1 280 330 18 -26 0 1 "2" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>
  <GND * 1 280 360 0 0 0 0>
  <SUBST Subst1 1 130 480 -30 24 0 0 "4.4" 1 "1.6 mm" 1 "35 um" 1 "0.02" 1 "1.72e-08" 1 "1.5e-07" 1>
  <.SP SP1 1 300 450 0 61 0 0 "lin" 1 "0.5 GHz" 1 "6 GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>
  <Eqn Eqn1 1 560 470 -31 16 0 0 "dB_S11=dB(S[1,1])" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
</Components>
<Wires>
  <100 260 100 300 "" 0 0 0 "">
  <100 260 130 260 "" 0 0 0 "">
  <280 260 280 300 "" 0 0 0 "">
  <190 260 280 260 "" 0 0 0 "">
</Wires>
<Diagrams>
  <Rect 780 710 480 300 3 #c0c0c0 1 00 0 5e+08 5.5e+08 6e+09 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">
	<"dB_S11" #0000ff 2 3 0 0 0>
	<"dB_S21" #ff0000 2 3 0 0 0>
  </Rect>
</Diagrams>
<Paintings>
  <Text 90 -40 12 #000000 0 "50 ohm line, 30 mm, FR-4\nThe first check of any solver: S11 below -25 dB.">
</Paintings>
