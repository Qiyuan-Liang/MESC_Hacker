"""Local two-anchor drawing and editing; never calls MES or a device adapter."""
from types import SimpleNamespace
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore,QtGui,QtWidgets
from .vendor.viewer import StackViewer
from .geometry import line_anchors,validate_anchors,anchor_symbol


class LineViewer(StackViewer):
    def __init__(self):
        super().__init__()
        self.line_items=[]
        self.anchor_item=pg.ScatterPlotItem(pxMode=True)
        self.anchor_item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        self.anchor_item.setZValue(12);self.view.addItem(self.anchor_item)
        self.draft_item=pg.ScatterPlotItem(pxMode=True,symbol='s',size=12,pen='w',brush=None)
        self.draft_item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        self.draft_item.setZValue(13);self.view.addItem(self.draft_item)
        self.selected_anchor=None

    def set_markers(self,project,z_index,selected_cell_id=None):
        points=[c for c in project.cells if c.roi_kind=='point']
        super().set_markers(SimpleNamespace(groups=project.groups,cells=points),z_index,selected_cell_id)
        for item in self.line_items:self.view.removeItem(item)
        self.line_items=[];spots=[]
        groups={g.group_id:g for g in project.groups if g.visible}
        for number,cell in enumerate(project.cells,1):
            group=groups.get(cell.group_id)
            if cell.roi_kind!='line' or group is None:continue
            anchors=line_anchors(cell)
            color=QtGui.QColor(group.color);color.setAlphaF(group.opacity)
            curve=pg.PlotCurveItem(anchors[:,0],anchors[:,1],pen=pg.mkPen(color,width=2))
            curve.setZValue(9);self.view.addItem(curve);self.line_items.append(curve)
            label=pg.TextItem(cell.label or str(number),color=color,anchor=(1,0))
            label.setPos(*anchors[0,:2]);label.setZValue(14)
            self.view.addItem(label);self.line_items.append(label)
            for index,p in enumerate(anchors):
                selected=self.selected_anchor==(cell.cell_id,index)
                spots.append(dict(pos=p[:2],symbol=anchor_symbol(p[2],z_index),size=max(8,group.marker_size),
                    pen=pg.mkPen('w' if selected else color,width=2),brush=pg.mkBrush(color),
                    data=(cell.cell_id,index)))
        self.anchor_item.setData(spots)


class LineEditingMixin:
    def __init__(self,*args,**kwargs):
        self.pending_anchor=None;self.selected_anchor=None;self.drag_anchor=None
        super().__init__(*args,**kwargs)
        self.cancel_line_shortcut=QtGui.QShortcut(QtGui.QKeySequence('Escape'),self)
        self.cancel_line_shortcut.activated.connect(self.cancel_pending_line)

    def create_viewer(self):return LineViewer()

    def _annotation_panel(self):
        panel=super()._annotation_panel();layout=panel.layout()
        row=QtWidgets.QHBoxLayout();row.addWidget(QtWidgets.QLabel('Mode'))
        self.roi_mode=QtWidgets.QComboBox();self.roi_mode.addItems(['Point','Line'])
        self.roi_mode.currentIndexChanged.connect(self.change_drawing_mode)
        row.addWidget(self.roi_mode,1);layout.insertLayout(0,row)
        self.line_hint=QtWidgets.QLabel('Line: two clicks; anchors may be on different Z planes.')
        self.line_hint.setWordWrap(True);layout.insertWidget(1,self.line_hint);self.line_hint.hide()
        self.cancel_line_button=QtWidgets.QPushButton('Cancel unfinished line')
        self.cancel_line_button.clicked.connect(self.cancel_pending_line);self.cancel_line_button.hide()
        layout.insertWidget(2,self.cancel_line_button)
        self.anchor_editor=QtWidgets.QWidget();edit=QtWidgets.QHBoxLayout(self.anchor_editor)
        edit.setContentsMargins(0,0,0,0)
        self.anchor_choice=QtWidgets.QComboBox();self.anchor_choice.addItems(['Anchor 1','Anchor 2'])
        self.anchor_choice.currentIndexChanged.connect(self.choose_anchor)
        self.anchor_z=QtWidgets.QDoubleSpinBox();self.anchor_z.setDecimals(2);self.anchor_z.setMinimum(1)
        self.anchor_z.setPrefix('Z plane ');self.anchor_z.setToolTip('Change the selected anchor depth. Dragging an anchor assigns it to the displayed plane.')
        self.anchor_z.valueChanged.connect(self.edit_anchor_depth)
        edit.addWidget(self.anchor_choice);edit.addWidget(self.anchor_z,1)
        layout.insertWidget(4,self.anchor_editor);self.anchor_editor.hide()
        return panel

    def change_drawing_mode(self,*_):
        self.cancel_pending_line();self.line_hint.setVisible(self.roi_mode.currentText()=='Line')

    def cancel_pending_line(self,*_):
        self.pending_anchor=None
        if hasattr(self,'cancel_line_button'):self.cancel_line_button.hide()
        if hasattr(self,'viewer') and hasattr(self.viewer,'draft_item'):self.viewer.draft_item.setData([])

    def _reset_stack_navigation(self):
        self.cancel_pending_line();self.selected_anchor=None;self.drag_anchor=None
        super()._reset_stack_navigation()

    def add_cell_from_click(self,x,y):
        if not hasattr(self,'roi_mode') or self.roi_mode.currentText()=='Point':
            return super().add_cell_from_click(x,y)
        if self.stack is None:return
        if self.ignore_next_click:self.ignore_next_click=False;return
        if self.suppress_next_click_add:self.suppress_next_click_add=False;return
        if not(0<=x<self.stack.size_x and 0<=y<self.stack.size_y):return
        point=[float(x),float(y),float(self.current_z)]
        if self.pending_anchor is None:
            self.pending_anchor=(point,self.active_group_combo.currentData())
            self.viewer.draft_item.setData([dict(pos=point[:2])]);self.cancel_line_button.show()
            self.statusBar().showMessage('First anchor set. Choose a Z plane and click the second anchor; Escape cancels.')
            return
        first,group=self.pending_anchor
        if self.project.group_by_id(group) is None:self.cancel_pending_line();return
        try:anchors=validate_anchors([first,point],[self.stack.size_x,self.stack.size_y,self.stack.size_z])
        except ValueError as exc:self.statusBar().showMessage(str(exc));return
        self.record_undo('Add Line ROI');mid=anchors.mean(axis=0)
        cell=self.project.add_cell(mid[0],mid[1],int(round(mid[2])),group,None)
        cell.roi_kind='line';cell.anchors=anchors.tolist();cell.source='manual Line'
        self.selected_cell_id=cell.cell_id;self.selected_anchor=(cell.cell_id,1)
        self.cancel_pending_line();self.refresh_cell_table();self.refresh_cell_count();self.refresh_markers()

    def anchor_at(self,x,y):
        if self.stack is None:return None
        groups={g.group_id:g for g in self.project.groups if g.visible};hits=[]
        for cell in self.project.cells:
            group=groups.get(cell.group_id)
            if cell.roi_kind!='line' or group is None:continue
            for index,p in enumerate(line_anchors(cell)):
                distance=self.viewer.view_distance_in_pixels(x,y,p[0],p[1])
                if distance<=max(7,group.marker_size/2+3):hits.append((distance,abs(p[2]-self.current_z),cell.cell_id,index))
        if not hits:return None
        _,_,cell_id,index=min(hits);return cell_id,index

    def on_image_left_pressed(self,x,y):
        if self.pending_anchor is not None:
            self.drag_anchor=None;self.dragging_cell_id=None;self.viewer.set_dragging_cell(False)
            return
        self.drag_anchor=self.anchor_at(x,y)
        if self.drag_anchor is None:return super().on_image_left_pressed(x,y)
        self.selected_anchor=self.drag_anchor;self.selected_cell_id=self.drag_anchor[0]
        self.drag_started=False;self.drag_undo_recorded=False;self.drag_press_pos=(x,y)
        self.viewer.set_dragging_cell(True);self.refresh_markers()

    def on_image_left_dragged(self,x,y):
        if self.drag_anchor is None:return super().on_image_left_dragged(x,y)
        if not self.drag_started and self.viewer.view_distance_in_pixels(*self.drag_press_pos,x,y)<3:return
        if not self.drag_undo_recorded:self.record_undo('Move Line anchor');self.drag_undo_recorded=True
        self.drag_started=True;self.set_anchor(self.drag_anchor,x,y,self.current_z)

    def on_image_left_released(self,x,y):
        if self.drag_anchor is None:return super().on_image_left_released(x,y)
        if self.drag_started:self.set_anchor(self.drag_anchor,x,y,self.current_z)
        self.drag_anchor=None;self.drag_started=False;self.drag_undo_recorded=False;self.drag_press_pos=None
        self.viewer.set_dragging_cell(False)

    def set_anchor(self,identity,x,y,z):
        cell=next((c for c in self.project.cells if c.cell_id==identity[0]),None)
        if cell is None:return
        anchors=line_anchors(cell).copy()
        anchors[identity[1]]=[np.clip(x,0,self.stack.size_x-1),np.clip(y,0,self.stack.size_y-1),z]
        try:anchors=validate_anchors(anchors,[self.stack.size_x,self.stack.size_y,self.stack.size_z])
        except ValueError as exc:self.statusBar().showMessage(str(exc));return
        cell.anchors=anchors.tolist();self.refresh_cell_table();self.refresh_markers()

    def move_line_center(self,cell,x,y):
        anchors=line_anchors(cell);delta=np.array([x,y,self.current_z])-anchors.mean(axis=0)
        try:points=validate_anchors(anchors+delta,[self.stack.size_x,self.stack.size_y,self.stack.size_z])
        except ValueError as exc:self.statusBar().showMessage(str(exc));return
        cell.anchors=points.tolist();self.selected_cell_id=cell.cell_id
        self.refresh_cell_table();self.refresh_markers()

    def refresh_markers(self):
        if hasattr(self.viewer,'selected_anchor'):self.viewer.selected_anchor=self.selected_anchor
        super().refresh_markers()
        if self.pending_anchor is not None:
            point,_=self.pending_anchor
            self.viewer.draft_item.setData([dict(pos=point[:2],symbol=anchor_symbol(point[2],self.current_z))])
        if not hasattr(self,'anchor_editor'):return
        cell=next((c for c in self.project.cells if c.cell_id==self.selected_cell_id and c.roi_kind=='line'),None)
        self.anchor_editor.setVisible(cell is not None)
        if cell is None:return
        index=self.selected_anchor[1] if self.selected_anchor and self.selected_anchor[0]==cell.cell_id else 0
        for widget in (self.anchor_choice,self.anchor_z):widget.blockSignals(True)
        self.anchor_choice.setCurrentIndex(index);self.anchor_z.setMaximum(self.stack.size_z)
        self.anchor_z.setValue(line_anchors(cell)[index,2]+1)
        for widget in (self.anchor_choice,self.anchor_z):widget.blockSignals(False)

    def choose_anchor(self,index):
        cell=next((c for c in self.project.cells if c.cell_id==self.selected_cell_id and c.roi_kind=='line'),None)
        if cell:self.selected_anchor=(cell.cell_id,index);self.refresh_markers()

    def edit_anchor_depth(self,value):
        cell=next((c for c in self.project.cells if c.cell_id==self.selected_cell_id and c.roi_kind=='line'),None)
        if cell is None:return
        identity=(cell.cell_id,self.anchor_choice.currentIndex());p=line_anchors(cell)[identity[1]]
        self.record_undo('Change Line anchor Z');self.selected_anchor=identity
        self.set_anchor(identity,p[0],p[1],value-1)
        self.set_z(int(round(value-1)))
