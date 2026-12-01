"""Display-only iteration history. No controller or hardware imports.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np


class IterationReview:
    def reset_review(self):
        self.qc_results={};self.qc_selected=None;self.update_review_buttons()

    def update_review_buttons(self):
        keys=sorted(getattr(self,'qc_results',{}))
        current=self.qc_selected if self.qc_selected in keys else keys[-1] if keys else None
        i=keys.index(current) if current is not None else -1
        self.previous_iteration.setEnabled(i>0)
        self.next_iteration.setEnabled(0<=i<len(keys)-1)
        self.review_label.setText(f'Iteration {current}' if keys else 'No images')
        self.review_label.setToolTip('Latest iteration' if keys and current==keys[-1] else '')

    def review_iteration(self,direction):
        keys=sorted(self.qc_results)
        if not keys:return
        current=self.qc_selected if self.qc_selected in keys else keys[-1]
        index=max(0,min(len(keys)-1,keys.index(current)+direction))
        self.qc_selected=None if index==len(keys)-1 else keys[index]
        record=self.qc_results[keys[index]]
        if 'overlay' in record:self.live_visual=record['overlay'];self.render_images()
        else:self.live_visual=None;self.image_items[0].clear()
        if 'profile' in record:self.draw_depth_profile(record['profile'])
        else:self.profile_plot.clear()
        self.update_review_buttons()

    def remember_review(self,event,kind):
        iteration=event.get('iteration',getattr(self,'current_live_iteration',1))
        record=self.qc_results.setdefault(iteration,{})
        record[kind]={k:np.array(v,copy=True) if isinstance(v,np.ndarray) else v for k,v in event.items()}
        self.update_review_buttons()
        return self.qc_selected is None or self.qc_selected==iteration
