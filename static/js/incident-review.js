(function initIncidentReview(){
  const panel=document.querySelector("[data-incident-review]");
  if(!panel)return;
  const feedback=panel.querySelector("[data-review-feedback]");
  const note=panel.querySelector("#incidentReviewNote");
  const label=panel.querySelector("[data-review-state-label]");
  const buttons=[...panel.querySelectorAll("[data-review-choice]")];
  const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
  const categories=["Fire","Medical","Road Accident","Security","Flood","Other"];
  const categoryLabel=document.createElement("label");
  categoryLabel.htmlFor="incidentVerifiedCategory";
  categoryLabel.textContent="Human-reviewed category (required to confirm)";
  const categorySelect=document.createElement("select");
  categorySelect.id="incidentVerifiedCategory";
  categorySelect.className="incident-verified-category";
  const promptOption=document.createElement("option");
  promptOption.value="";promptOption.textContent="Select the category verified by the operator";
  promptOption.disabled=true;promptOption.selected=true;
  categorySelect.appendChild(promptOption);
  categories.forEach(category=>{
    const option=document.createElement("option");
    option.value=category;option.textContent=category;
    categorySelect.appendChild(option);
  });
  const noteLabel=note?.previousElementSibling;
  if(noteLabel){noteLabel.before(categoryLabel,categorySelect);}
  if(!csrf){feedback.textContent="Security token is unavailable. Refresh this page and try again.";feedback.classList.add("is-error");return;}
  buttons.forEach(button=>button.addEventListener("click",async()=>{
    const state=button.dataset.reviewChoice;
    const operatorNote=(note?.value||"").trim();
    if((state==="SUSPECTED"||state==="CONFIRMED")&&!operatorNote){feedback.textContent="Add an evidence-based operator note before marking this report suspected or confirmed.";feedback.className="review-feedback is-error";note?.focus();return;}
    if(state==="CONFIRMED"&&!categorySelect.value){feedback.textContent="Choose the category verified by the human operator before confirming this report.";feedback.className="review-feedback is-error";categorySelect.focus();return;}
    buttons.forEach(item=>item.disabled=true);
    feedback.textContent="Saving the human verification decision…";feedback.className="review-feedback";
    try{
      const response=await fetch("/api/incidents/"+encodeURIComponent(panel.dataset.incidentId)+"/review",{method:"POST",headers:{"Content-Type":"application/json","Accept":"application/json","X-CSRFToken":csrf},body:JSON.stringify({review_state:state,note:operatorNote,verified_category:categorySelect.value}),cache:"no-store"});
      const data=await response.json().catch(()=>({}));
      if(!response.ok||!data.success)throw new Error(data.message||"Could not save the verification decision.");
      panel.dataset.reviewState=state;
      label.textContent=state;label.className="review-state-pill review-state-"+state.toLowerCase();
      feedback.textContent="Decision saved. Refreshing the incident audit history…";feedback.className="review-feedback is-success";
      window.location.reload();
    }catch(error){feedback.textContent=error.message||"Network error. Please retry.";feedback.className="review-feedback is-error";buttons.forEach(item=>item.disabled=false);}
  }));

  const ownerPanel=document.querySelector("[data-triage-owner]");
  if(ownerPanel){
    const ownerSelect=ownerPanel.querySelector("#triageOwnerSelect");
    const ownerNote=ownerPanel.querySelector("#triageOwnerNote");
    const save=ownerPanel.querySelector("[data-triage-save]");
    const ownerFeedback=ownerPanel.querySelector("[data-triage-feedback]");
    save?.addEventListener("click",async()=>{
      const rawId=ownerSelect?.value||"";
      const assignedUserId=rawId===""?0:Number(rawId);
      if(!Number.isSafeInteger(assignedUserId)||assignedUserId<0){
        ownerFeedback.textContent="Choose a valid administrator.";ownerFeedback.className="review-feedback is-error";return;
      }
      save.disabled=true;ownerFeedback.textContent="Saving triage ownership…";ownerFeedback.className="review-feedback";
      try{
        const response=await fetch("/api/incidents/"+encodeURIComponent(ownerPanel.dataset.incidentId)+"/triage-assignment",{
          method:"POST",
          headers:{"Content-Type":"application/json","Accept":"application/json","X-CSRFToken":csrf},
          body:JSON.stringify({assigned_user_id:assignedUserId,note:(ownerNote?.value||"").trim()}),
          cache:"no-store"
        });
        const data=await response.json().catch(()=>({}));
        if(!response.ok||!data.success)throw new Error(data.message||"Could not update triage ownership.");
        ownerFeedback.textContent=data.assigned_user_name?("Assigned to "+data.assigned_user_name+". Audit history updated."):"Triage ownership cleared. Audit history updated.";
        ownerFeedback.className="review-feedback is-success";
        if(ownerNote)ownerNote.value="";
        window.location.reload();
      }catch(error){
        ownerFeedback.textContent=error.message||"Network error. Please retry.";
        ownerFeedback.className="review-feedback is-error";
        save.disabled=false;
      }
    });
  }
})();
