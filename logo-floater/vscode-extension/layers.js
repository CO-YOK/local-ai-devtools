(function(){
var prev=app.preferences.rulerUnits,d,count;
try{
app.preferences.rulerUnits=Units.PIXELS;
d=app.documents.add(900,240,72,"Brand",NewDocumentMode.RGB,DocumentFill.TRANSPARENT);
for(var i=0;i<parts.length;i++){
 var p=parts[i],l=d.artLayers.add(),c=new SolidColor();
 c.rgb.hexValue=p.color;
 if(p.points){d.selection.select(p.points);d.selection.fill(c);d.selection.deselect()}
 else{l.kind=LayerKind.TEXT;var t=l.textItem;t.contents=p.value;t.font="MicrosoftYaHei-Bold";t.size=new UnitValue(p.size,"pt");t.position=[p.x,p.y];t.color=c}
 l.name=p.label;
}
d.artLayers[d.artLayers.length-1].remove();
count=d.artLayers.length;
var opts=new PhotoshopSaveOptions();opts.layers=true;
d.saveAs(new File(base+"logo.psd"),opts,false,Extension.LOWERCASE);
d.saveAs(new File(base+"logo.png"),new PNGSaveOptions(),true,Extension.LOWERCASE);
}finally{if(d)d.close(SaveOptions.DONOTSAVECHANGES);app.preferences.rulerUnits=prev}
return String(count)
})();
