"use strict";
const $ = (id) => document.getElementById(id);
const state = {csrf: document.querySelector('meta[name="csrf-token"]').content, user: null, tables: [], key: null, query: "", version: 0, modal: null};
const icons = {users:"◉",buyers:"◎",sellers:"▣",administrators:"◇",categories:"▦",products:"▤",orders:"≡","order-items":"☷",payments:"$","shipments":"↗"};
const descriptions = {
  users:"View registered accounts and remove eligible buyer or seller accounts.",
  buyers:"View buyer profiles and shipping addresses.",
  sellers:"View seller profiles and store information.",
  administrators:"View administrator accounts.",
  categories:"Browse product categories.",
  products:"Browse available products and inventory.",
  orders:"View and manage order transactions.",
  "order-items":"View quantities and prices recorded at purchase.",
  payments:"Track payment records and verification status.",
  shipments:"View shipping details and delivery progress."
};
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function alertBox(id, text="", success=false) {
  const node = $(id);
  node.hidden = !text;
  node.textContent = text;
  node.classList.toggle("success", success);
}
function formatPrice(value) {
  return "Rp " + Number(value).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
}
async function api(path, method="GET", data) {
  const options = {method, headers: {"Accept":"application/json", "X-CSRF-Token":state.csrf}};
  if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  const reply = await fetch("/api/" + path, options);
  const result = await reply.json().catch(()=>({error:"Unexpected server response."}));
  if (result.csrf) state.csrf = result.csrf;
  if (!reply.ok) throw new Error(result.error || "Request failed.");
  return result;
}
function authPage(register=false) {
  state.version++;
  state.user = null;
  $("loading").hidden = true;
  $("workspace").hidden = true;
  $("auth").hidden = false;
  $("login-form").hidden = register;
  $("register-form").hidden = !register;
  alertBox("login-alert"); alertBox("register-alert");
}
function formData(form) {return Object.fromEntries(new FormData(form));}
async function submitAuth(e, kind) {
  e.preventDefault();
  const form = e.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  alertBox(kind+"-alert");
  try {
    const data = formData(form);
    const result = await api(kind, "POST", data);
    if (kind==="login") {
      form.reset();
      await workspace(result.user);
    } else {
      authPage();
      $("login-form").elements.email.value=data.email;
      form.reset(); updateRegistration();
      alertBox("login-alert",result.message,true);
    }
  } catch (error) {alertBox(kind+"-alert",error.message);}
  finally {button.disabled=false;}
}
function updateRegistration() {
  const seller=$("register-role").value==="Seller";
  $("seller-fields").hidden=!seller;
  $("buyer-fields").hidden=seller;
  $("register-form").elements.shipping_address.required=!seller;
  $("register-form").elements.store_name.required=seller;
  $("register-form").elements.bank_account_number.required=seller;
}
$("login-form").addEventListener("submit",e=>submitAuth(e,"login"));
$("register-form").addEventListener("submit",e=>submitAuth(e,"register"));
$("show-register").addEventListener("click",()=>authPage(true));
$("show-login").addEventListener("click",()=>authPage());
$("register-role").addEventListener("change",updateRegistration);
document.querySelectorAll("[data-email]").forEach(b=>b.onclick=()=>{
  $("login-form").elements.email.value=b.dataset.email;
  $("login-form").elements.password.value=b.dataset.password;
  $("login-form").elements.password.focus();
});
$("logout").addEventListener("click",async()=>{
  try {await api("logout","POST"); authPage();}
  catch(e){alertBox("page-alert",e.message);}
});
$("menu-toggle").onclick=()=>$("sidebar").classList.toggle("open");
function textFor(key) {
  const role=state.user.user_role;
  if(key==="products") return role==="Administrator"?"Review and approve seller product listings.":role==="Seller"?"Manage your listings, prices, inventory and approval status.":"Shop products approved by an administrator.";
  if(key==="categories"&&role==="Administrator")return "Create, edit and remove product categories.";
  if(key==="payments")return role==="Administrator"?"Verify pending payments. Completed payments unlock shipping.":role==="Buyer"?"Submit a payment for your order or retry a failed payment.":"Monitor payments for your orders.";
  if(key==="orders"&&role==="Buyer")return "Create an order from one seller and track your purchases.";
  if(key==="shipments"&&role==="Seller")return "Prepare shipments for verified orders and update delivery progress.";
  return descriptions[key]||"";
}
async function workspace(user) {
  state.user=user;
  const result=await api("tables");
  state.tables=result.tables;
  $("auth").hidden=true;
  $("loading").hidden=true;
  $("workspace").hidden=false;
  $("account-name").textContent=user.full_name;
  $("account-role").textContent=user.user_role;
  $("role-tag").textContent=user.user_role;
  $("avatar").textContent=user.full_name.split(/\s+/).slice(0,2).map(x=>x.charAt(0)).join("").toUpperCase();
  await selectTable(user.user_role==="Administrator"?"products":"products");
}
function renderNav() {
  $("navigation").replaceChildren();
  for (const table of state.tables) {
    const button=el("button",null,"nav-item"+(table.key===state.key?" active":""));
    button.append(el("span",icons[table.key]||"•","nav-icon"),el("span",table.title));
    if (table.key===state.key) button.setAttribute("aria-current","page");
    button.onclick=()=>selectTable(table.key);
    $("navigation").append(button);
  }
}
async function selectTable(key) {
  state.key=key;state.query="";$("search").value="";
  $("sidebar").classList.remove("open");
  renderNav();
  await loadTable();
}
$("search-form").onsubmit=e=>{e.preventDefault();state.query=$("search").value.trim();loadTable();};
$("clear-search").onclick=()=>{state.query="";$("search").value="";loadTable();};
async function loadTable(message="") {
  const version=++state.version, key=state.key;
  const meta=state.tables.find(t=>t.key===key);
  if(!meta)return;
  $("page-title").textContent=meta.title;
  $("breadcrumb").textContent=meta.title;
  $("page-description").textContent=textFor(key);
  $("add-record").hidden=true;
  $("table-area").replaceChildren(el("div","Loading records…","empty"));
  $("count").textContent="";$("footer-count").textContent="";
  alertBox("page-alert",message,!!message);
  try {
    const data=await api("tables/"+key+"?"+new URLSearchParams({q:state.query}));
    if(version!==state.version)return;
    const buyerCatalog=key==="products"&&state.user.user_role==="Buyer";
    $("add-record").hidden=!(data.can_add||buyerCatalog);
    $("add-record").textContent=key==="orders"||buyerCatalog?"+ Create order":"+ Add "+data.singular.toLowerCase();
    $("add-record").onclick=()=>key==="orders"||buyerCatalog?openOrder():openForm(key);
    $("count").textContent=data.rows.length+" record"+(data.rows.length!==1?"s":"");
    $("footer-count").textContent="Showing "+data.rows.length+" of "+data.total+" records";
    renderTable(data);
  } catch(e){if(version!==state.version)return;$("table-area").replaceChildren(el("div","Unable to load records.","empty"));alertBox("page-alert",e.message);}
}
function renderTable(data) {
  const wrap=$("table-area");wrap.replaceChildren();
  if(!data.rows.length){
    const empty=el("div",null,"empty");empty.append(el("strong",state.query?"No matching records":"No records yet"),el("span",state.query?"Try a different search.":"New records will appear here."));wrap.append(empty);return;
  }
  const table=el("table"),thead=el("thead"),head=el("tr"),tbody=el("tbody");
  // Product name first, then the IDs and metadata from the original schema.
  let columns=data.columns.map((c,i)=>({...c,index:i}));
  if(data.key==="products")columns.sort((a,b)=> (a.name==="product_name"?-1:b.name==="product_name"?1:a.index-b.index));
  const actionable=data.rows.some(r=>r.actions.length);
  for(const c of columns)head.append(el("th",c.label));
  if(actionable)head.append(el("th","Actions"));
  thead.append(head);table.append(thead);
  for(const row of data.rows){
    const tr=el("tr");
    for(const c of columns){
      const cell=row.cells[c.index],td=el("td");
      if(c.name.endsWith("_status") || c.name==="user_role")td.append(el("span",cell.text,"pill "+cell.text.toLowerCase()));
      else if(cell.kind==="decimal"){td.textContent="Rp "+cell.text;td.className="numeric";}
      else {td.textContent=cell.text;if(c.name==="product_name"||c.name==="full_name")td.className="name";if(cell.kind==="integer"||cell.kind==="auto")td.classList.add("numeric");}
      tr.append(td);
    }
    if(actionable){
      const td=el("td");const actions=el("div",null,"actions");
      for(const mode of row.actions){
        const label=mode==="delete"?"Delete":data.key==="products"&&state.user.user_role==="Administrator"?"Review":data.key==="payments"?"Verify":"Edit";
        const button=el("button",label,"row-button "+mode);
        button.onclick=()=>mode==="delete"?openDelete(data.key,row.pk,data.singular):openForm(data.key,row.pk);
        actions.append(button);
      }
      if(!row.actions.length)td.textContent="—";
      else td.append(actions);
      tr.append(td);
    }
    tbody.append(tr);
  }
  table.append(tbody);wrap.append(table);
}
function modal(title,subtitle="",button="Save changes") {
  $("dialog-title").textContent=title;$("dialog-subtitle").textContent=subtitle;
  $("dialog-fields").replaceChildren();alertBox("dialog-alert");
  $("dialog-submit").textContent=button;$("dialog-submit").classList.remove("danger");
  $("dialog-submit").disabled=false;
  if(!$("record-dialog").open)$("record-dialog").showModal();
}
function closeModal(){if(!$("dialog-submit").disabled)$("record-dialog").close();}
$("dialog-close").onclick=closeModal;
$("dialog-cancel").onclick=closeModal;
$("record-dialog").addEventListener("cancel",e=>{if($("dialog-submit").disabled)e.preventDefault();});
async function openForm(key,id=null){
  const version=state.version;
  try{
    const form=await api("forms/"+key+(id?"?"+new URLSearchParams({id}):""));
    if(state.version!==version)return;
    state.modal={kind:"record",key,id};
    modal(form.title,id?"Record #"+id:"Complete the required fields.",id?"Save changes":"Create record");
    for(const f of form.fields){
      const label=el("label",null,"form-field");
      label.append(el("span",f.label+(f.required?" *":"")));
      let field;
      if(f.input==="choice"||f.input==="lookup"){
        field=el("select");
        const opts=f.input==="choice"?f.choices.map(c=>({id:c,label:c})):f.options;
        if(!f.required||!f.value) {const opt=el("option", "Select "+f.label.toLowerCase()); opt.value="";field.append(opt);}
        for(const opt of opts){const o=el("option",opt.label);o.value=opt.id;field.append(o);}
        if(f.input==="lookup"&&opts.length===0)label.append(el("small","No eligible records available."));
      }else if(f.input==="textarea"){field=el("textarea");field.rows=3;}
      else{
        field=el("input");field.type=f.input==="integer"||f.input==="decimal"?"number":f.name==="password"?"password":"text";
        if(f.input==="integer"){field.step="1";field.min="0";}
        if(f.input==="decimal"){field.step="0.01";field.min="0.01";}
      }
      field.name=f.name;field.required=f.required;field.value=f.value??"";
      if(f.max_length)field.maxLength=f.max_length;
      label.append(field);if(f.hint)label.append(el("small",f.hint));$("dialog-fields").append(label);
    }
    if(key==="payments"&&!id){
      $("dialog-fields").append(el("p","The amount is calculated from the order. This is a simulated payment, not a real transfer.","muted"));
    }
  }catch(e){alertBox("page-alert",e.message);}
}
function openDelete(key,id,singular){
  state.modal={kind:"delete",key,id};
  modal("Delete "+singular.toLowerCase(),"Record #"+id,"Delete record");
  $("dialog-submit").classList.add("danger");
  $("dialog-fields").append(el("p","Are you sure you want to delete this record? The database will prevent deletion if other records depend on it.","muted"));
}
async function openOrder(){
  const version=state.version;
  try{
    const {products}=await api("order-products");
    if(state.version!==version)return;
    state.modal={kind:"order",key:"orders",products};
    modal("Create order","Choose products from one seller only.","Confirm order");
    const list=el("div",null,"cart-products");
    if(!products.length)list.append(el("p","No approved products in stock.","muted"));
    for(const p of products){
      const row=el("label",null,"cart-product"),info=el("div",null,"cart-product-info");
      info.append(el("strong",p.product_name),el("small",p.store_name+" · "+formatPrice(p.price)+" · "+p.stock_quantity+" in stock"));
      const input=el("input");
      input.type="number";input.min=0;input.max=p.stock_quantity;input.step=1;input.value=0;
      input.name="quantity_"+p.product_id;input.dataset.seller=p.seller_id;
      input.setAttribute("aria-label","Quantity for "+p.product_name);
      input.oninput=updateCart;row.append(info,input);list.append(row);
    }
    const total=el("div",null,"cart-total");
    total.append(el("span","Order total"),el("strong",formatPrice(0)));
    total.lastChild.id="cart-total";
    $("dialog-fields").append(list,total);
    updateCart();
  }catch(e){alertBox("page-alert",e.message);}
}
function updateCart(){
  const products=state.modal.products, quantities=[...$("dialog-fields").querySelectorAll("input")];
  const chosen=quantities.filter(q=>Number(q.value)>0);
  const seller=chosen[0]?.dataset.seller;
  let total=0;
  for(const input of quantities){
    input.disabled=!!seller&&seller!==input.dataset.seller&&Number(input.value)===0;
    const p=products.find(p=>input.name==="quantity_"+p.product_id);
    total+=Math.round(Number(p.price)*100)*Math.max(0,Number(input.value)||0);
  }
  $("cart-total").textContent=formatPrice(total/100);
}
$("record-form").onsubmit=async e=>{
  e.preventDefault();
  const m=state.modal;
  if(!m)return;
  let method="POST",data,path="tables/"+m.key;
  if(m.kind==="delete"){method="DELETE";path+="/"+m.id;}
  else if(m.kind==="order"){
    data={items:m.products.map(p=>({product_id:p.product_id,quantity:Number($("record-form").elements["quantity_"+p.product_id].value)})).filter(p=>p.quantity>0)};
    if(!data.items.length){alertBox("dialog-alert","Select at least one product.");return;}
  }else{
    data=formData($("record-form"));
    if(m.id){method="PATCH";path+="/"+m.id;}
  }
  $("dialog-submit").disabled=true;alertBox("dialog-alert");
  try{
    const result=await api(path,method,data);
    $("record-dialog").close();
    if(m.kind==="order"&&state.key!=="orders"){state.key="orders";state.query="";$("search").value="";renderNav();}
    await loadTable(result.message);
  }catch(error){alertBox("dialog-alert",error.message);}
  finally{$("dialog-submit").disabled=false;}
};
(async()=>{
  try{const s=await api("session");if(s.user)await workspace(s.user);else authPage();}
  catch(e){authPage();alertBox("login-alert",e.message);}
})();
