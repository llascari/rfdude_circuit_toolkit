import ezdxf

# create a new DXF R2010 document
doc = ezdxf.new("R2010")

# add new entities to the modelspace
msp = doc.modelspace()
# add a LINE entity
msp.add_line((0, 0), (10, 0), dxfattribs={"linetype": "CONTINUOUS"})
msp.add_line((10, 0), (10, 5), dxfattribs={"linetype": "CONTINUOUS"})
msp.add_line((10, 5), (0, 5), dxfattribs={"linetype": "CONTINUOUS"})
msp.add_line((0, 5), (0, 0), dxfattribs={"linetype": "CONTINUOUS"})
# save the DXF document
doc.saveas("dxf_output/linebox.dxf")
