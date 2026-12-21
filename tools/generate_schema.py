#!/usr/bin/env python3
"""Generate Room contracts from the approved DATABASE_SCHEMA.md; never infer fields.

DATABASE_SCHEMA.drawio is checked for the same ordered attributes. Run this after
an approved schema edit. Capture support is maintained separately from SQL types.
"""
from pathlib import Path
import hashlib, json, re, xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
KOTLIN=ROOT/'app/src/main/java/com/sanad/app'
FORMS=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']
CHILDREN={'MotherHistoryPregnancyAnomaly':('MotherHistory',4,'anomaly_type'), 'MotherHistoryDelivery':('MotherHistory',5,'delivery_number'), 'PregnancyVisit':('Pregnancy',9,'visit_number')}
LEGACY=dict(zip(['pregnancy_monitoring','identification_and_history','current_pregnancy','labor_and_delivery','early_postpartum_mother','early_postnatal_newborn','late_postpartum_mother','late_postnatal_newborn'],FORMS))
def write(path,text):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
def camel(s):return ''.join(p[:1].upper()+p[1:] for p in s.split('_'))
def quote(s):return json.dumps(s,ensure_ascii=False)
def load():
 tables={};current=None
 for line in (ROOT/'DATABASE_SCHEMA.md').read_text().splitlines():
  if line.startswith('#'):
   current=line.lstrip('#').strip()
   if current=='Storage':current=None
   else:tables.setdefault(current,[])
  if current is None:continue
  if not re.match(r'^\| `[^`]+`',line):continue
  name,typ,required,note=[p.strip().strip('`') for p in line.strip('|').split('|')]
  values=[]
  if 'Values:' in note:values=[v.strip().rstrip('.') for v in note.split('Values:',1)[1].split(',')]
  tables[current].append(dict(name=name,type=typ,required=required=='Yes',notes=note,values=values))
 assert len(tables)==13 and set(FORMS)<=tables.keys()
 # Ensure the editable diagram and text describe the same field order/types.
 tree=ET.parse(ROOT/'DATABASE_SCHEMA.drawio')
 for c in tree.findall("./diagram[@name='Attributes']/mxGraphModel/root/mxCell"):
  if c.get('id') not in tables:continue
  names=re.findall(r'(?:<hr>|<br>)([^<:]+):',c.get('value',''))
  assert names==[f['name'] for f in tables[c.get('id')]],c.get('id')
 for table,fields in tables.items():
  for f in fields:
   if f["type"]=="ENUM":f["postgres_enum"]=POSTGRES_ENUMS[enum_type(table,f)]
 return tables
ENUM_ALIASES = {('MotherLatePP',name): 'MotherEarlyPP'+camel(name) for name in ['conjunctiva_condition','perineum_condition','sphincter_condition','family_planning_method']}
ENUM_ALIASES.update({('NeonateLatePN',name):'NeonateEarlyPN'+camel(name) for name in ['feeding_method','breastfeeding_evaluation']})
def enum_type(table,f):return 'FormType' if table=='Record' and f['name']=='form_type' else ENUM_ALIASES.get((table,f['name']),table+camel(f['name']))
POSTGRES_ENUMS = dict(zip([
 'FormType','RecordDetailsHealthFacilityType','RecordDetailsFacilityMobility','MotherHistoryPregnancyAnomalyAnomalyType','PregnancyBloodGroup','PregnancyRhesusFactor','DeliveryDeliverySetting','DeliveryFacilityType','DeliveryDeliveryMode','DeliveryNewbornStatus','MotherEarlyPPVisitTiming','MotherEarlyPPConjunctivaCondition','MotherEarlyPPPerineumCondition','MotherEarlyPPSphincterCondition','MotherEarlyPPFamilyPlanningMethod','NeonateEarlyPNFeedingMethod','NeonateEarlyPNBreastfeedingEvaluation','MotherLatePPVisitTiming'],[
 'record_form_type','record_details_health_facility_type','record_details_facility_mobility','mother_history_pregnancy_anomaly_anomaly_type','pregnancy_blood_group','pregnancy_rhesus_factor','delivery_delivery_setting','delivery_facility_type','delivery_delivery_mode','delivery_newborn_status','mother_early_p_p_visit_timing','mother_early_p_p_conjunctiva_condition','mother_early_p_p_perineum_condition','mother_early_p_p_sphincter_condition','mother_early_p_p_family_planning_method','neonate_early_p_n_feeding_method','neonate_early_p_n_breastfeeding_evaluation','mother_late_p_p_visit_timing']))

def kt_type(table,f):
 t={'TEXT':'String','DATE':'String','TIMESTAMP':'Long','INTEGER':'Long','REAL':'Double','BOOLEAN':'Boolean','ENUM':enum_type(table,f),'TEXT[]':'List<String>'}[f['type']]
 return t+('?' if not f['required'] else '')
def sql_type(f):return {'TEXT':'TEXT','DATE':'TEXT','TIMESTAMP':'INTEGER','INTEGER':'INTEGER','REAL':'REAL','BOOLEAN':'INTEGER','ENUM':'TEXT','TEXT[]':'TEXT'}[f['type']]
def indexes(table):
 if table=='Record':return [('patient_id',),('created_at',),('review_status','created_at')]
 if table in FORMS:return [('record_id',)]
 if table in CHILDREN:return [('record_id',CHILDREN[table][2])]
 return []
def ddl(tables):
 result=[]
 for table,fields in tables.items():
  parts=[]
  for f in fields:
   col='`'+f['name']+'` '+sql_type(f)+(' NOT NULL' if f['required'] else '')
   if f['name']=='id':col+=' PRIMARY KEY'
   if table=='Record' and f['name']=='review_status':col+=' DEFAULT 0'
   if f['type']=='BOOLEAN':col+=' CHECK (`'+f['name']+'` IN (0,1))'
   if f['values']:col+=' CHECK (`'+f['name']+'` IN ('+','.join("'"+v+"'" for v in f['values'])+'))'
   if table=='Patient' and f['name']=='cin':col+=' CHECK (length(trim(`cin`)) > 0)'
   if table in CHILDREN and f['name']=='record_id':pass
   if table in CHILDREN and f['name'] in ['visit_number','delivery_number']:col+=' CHECK (`'+f['name']+'` BETWEEN 1 AND '+str(CHILDREN[table][1])+')'
   parts.append(col)
  if table=='Record':parts.append('FOREIGN KEY (`patient_id`) REFERENCES `Patient` (`id`) ON DELETE NO ACTION ON UPDATE NO ACTION')
  elif table not in ['Patient']:
   parts.append('FOREIGN KEY (`record_id`) REFERENCES `Record` (`id`) ON DELETE NO ACTION ON UPDATE NO ACTION')
   if table in CHILDREN:parts.append('FOREIGN KEY (`record_id`) REFERENCES `'+CHILDREN[table][0]+'` (`record_id`) ON DELETE NO ACTION ON UPDATE NO ACTION')
  result.append('CREATE TABLE IF NOT EXISTS `'+table+'` ('+', '.join(parts)+')')
  for cols in indexes(table):
   unique=table in FORMS or table in CHILDREN
   result.append('CREATE '+('UNIQUE ' if unique else '')+'INDEX IF NOT EXISTS `index_'+table+'_'+'_'.join(cols)+'` ON `'+table+'` ('+','.join('`'+c+'`' for c in cols)+')')
 return result
def generate():
 tables=load()
 manifest=dict(version=4,storage_buckets={'sanad-scans':dict(public=False)},source='DATABASE_SCHEMA.md',source_sha256=hashlib.sha256((ROOT/'DATABASE_SCHEMA.md').read_bytes()).hexdigest(),forms=FORMS,children={k:dict(parent=v[0],maximum_rows=v[1],key=v[2]) for k,v in CHILDREN.items()},tables=tables)
 write(ROOT/'schema/database.json',json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
 write(ROOT/'app/src/main/assets/models/database_schema.json',json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
 enums=['package com.sanad.app.domain.schema','', '// Generated by tools/generate_schema.py from the approved schema.']
 seen_enums=set()
 for table,fields in tables.items():
  for f in fields:
   if f['type']=='ENUM' and enum_type(table,f) not in seen_enums:
    seen_enums.add(enum_type(table,f));enums.append('enum class '+enum_type(table,f)+' { '+', '.join(f['values'])+' }')
 write(KOTLIN/'domain/schema/Enums.kt','\n'.join(enums)+'\n')
 for old in ['MedicalRecordEntity.kt','PatientEntity.kt']:(KOTLIN/'infrastructure/persistence/entity'/old).unlink(missing_ok=True)
 for table,fields in tables.items():
  out=['package com.sanad.app.infrastructure.persistence.entity','','import androidx.room.*','import com.sanad.app.domain.schema.*','','// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.']
  args=['tableName = '+quote(table)]
  if table=='Record':args.append('foreignKeys = [ForeignKey(entity = PatientEntity::class, parentColumns = ["id"], childColumns = ["patient_id"], onDelete = ForeignKey.NO_ACTION)]')
  elif table!='Patient':
   fk=['ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)']
   if table in CHILDREN:fk+=['ForeignKey(entity = '+CHILDREN[table][0]+'Entity::class, parentColumns = ["record_id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)']
   args.append('foreignKeys = ['+', '.join(fk)+']')
  ix=[]
  for cols in indexes(table):ix.append('Index(value = ['+', '.join(quote(c) for c in cols)+'], unique = '+str(table in FORMS or table in CHILDREN).lower()+')')
  if ix:args.append('indices = ['+', '.join(ix)+']')
  out+=['@Entity('+',\n    '.join(args)+')','data class '+table+'Entity(']
  for f in fields:
   annotation='@PrimaryKey ' if f['name']=='id' else ''
   if table=='Record' and f['name']=='review_status':annotation+='@ColumnInfo(defaultValue = "0") '
   default=' = null' if not f['required'] else ' = false' if f['name']=='review_status' else ''
   out.append('    '+annotation+'val '+f['name']+': '+kt_type(table,f)+default+',')
  out+=[')'];write(KOTLIN/'infrastructure/persistence/entity'/(table+'Entity.kt'),'\n'.join(out)+'\n')
 dao=['package com.sanad.app.infrastructure.persistence.dao','','import androidx.room.*','import kotlinx.coroutines.flow.Flow','import com.sanad.app.infrastructure.persistence.entity.*','','@Dao','interface SchemaDao {']
 for table in tables:
  dao+=['    @Upsert suspend fun put'+table+'(row: '+table+'Entity)', '    @Query('+quote('SELECT * FROM `'+table+'` WHERE '+('id' if table in ['Patient','Record'] else 'record_id')+' = :id')+') suspend fun get'+table+'(id: String): '+('List<'+table+'Entity>' if table in CHILDREN else table+'Entity?')]
  if table not in ['Patient','Record']:dao+=['    @Query('+quote('DELETE FROM `'+table+'` WHERE record_id = :id')+') suspend fun delete'+table+'(id: String)']
 dao+=['    @Query("SELECT * FROM Patient WHERE cin = :cin LIMIT 1") suspend fun patientByCin(cin: String): PatientEntity?', '    @Query("SELECT * FROM Patient ORDER BY last_name, first_name") fun patients(): Flow<List<PatientEntity>>', '    @Query("SELECT * FROM `Record` ORDER BY created_at DESC") fun records(): Flow<List<RecordEntity>>', '    @Query("DELETE FROM `Record` WHERE id = :id") suspend fun deleteRecord(id: String)', '}']
 write(KOTLIN/'infrastructure/persistence/dao/SchemaDao.kt','\n'.join(dao)+'\n')
 sql=ddl(tables);write(ROOT/'schema/database.sql',';\n\n'.join(sql)+';\n')
 out=['package com.sanad.app.infrastructure.persistence.database','','import androidx.sqlite.db.SupportSQLiteDatabase','','// Generated from the approved schema; no data may be fabricated during migration.','object SchemaSql {','    val tableNames = listOf('+', '.join(quote(t) for t in tables)+')','    val statements = listOf(']
 out+=['        '+quote(q)+',' for q in sql];out+=['    )','    fun create(db: SupportSQLiteDatabase) { statements.forEach(db::execSQL); installChecks(db) }','    fun installChecks(db: SupportSQLiteDatabase) {']
 for table,fields in tables.items():
  for f in fields:
   condition=None
   if f['type']=='BOOLEAN':condition='NEW.`'+f['name']+'` NOT IN (0,1)'
   elif f['values']:condition='NEW.`'+f['name']+'` NOT IN ('+','.join("'"+v+"'" for v in f['values'])+')'
   elif f['name']=='cin':condition='length(trim(NEW.`cin`)) = 0'
   if condition:
    for event in ['INSERT','UPDATE']:
     query='CREATE TRIGGER IF NOT EXISTS `'+table+'_'+f['name']+'_'+event+'` BEFORE '+event+' ON `'+table+'` WHEN '+condition+" BEGIN SELECT RAISE(ABORT, 'Invalid "+table+'.'+f['name']+"'); END"
     out.append('        db.execSQL('+quote(query)+')')
 for table in FORMS:
  for event in ['INSERT','UPDATE']:
   query=f"CREATE TRIGGER IF NOT EXISTS `{table}_type_{event}` BEFORE {event} ON `{table}` WHEN (SELECT form_type FROM `Record` WHERE id = NEW.record_id) IS NOT '{table}' BEGIN SELECT RAISE(ABORT, 'Record form_type does not match {table}'); END"
   out.append('        db.execSQL('+quote(query)+')')
 out+=['        db.execSQL('+quote("CREATE TRIGGER IF NOT EXISTS Record_type_immutable BEFORE UPDATE OF form_type ON `Record` WHEN OLD.form_type <> NEW.form_type BEGIN SELECT RAISE(ABORT, 'Record form_type is immutable'); END")+')','    }','}']
 write(KOTLIN/'infrastructure/persistence/database/SchemaSql.kt','\n'.join(out)+'\n')
 # Conversion lives at the boundary. SQL rows are typed; the OCR/review DTO is transient.
 out=['package com.sanad.app.infrastructure.persistence.repository','','import com.sanad.app.domain.schema.*','import com.sanad.app.infrastructure.persistence.entity.*','import com.sanad.app.infrastructure.persistence.dao.SchemaDao','import java.util.UUID','','object FormRows {','    suspend fun write(dao: SchemaDao, type: FormType, recordId: String, values: Map<String,String>) {','        val v = FieldValues(values)','        when (type) {']
 def expression(table,f,prefix=''):
  n=f['name'];key=prefix+n
  if n=='id':return 'UUID.randomUUID().toString()'
  if n=='record_id':return 'recordId'
  method={'TEXT':'text','DATE':'date','INTEGER':'integer','TIMESTAMP':'integer','REAL':'decimal','BOOLEAN':'boolean','ENUM':'text'}[f['type']]
  expr='v.'+method+'('+quote(key)+')'
  if f['type']=='ENUM':expr+='?.let { '+enum_type(table,f)+'.valueOf(it) }'
  if f['required']:expr+=' ?: error('+quote('Required field: '+key)+')'
  return expr
 for table in FORMS:
  out+=['            FormType.'+table+' -> {','                dao.put'+table+'('+table+'Entity(']
  out+=['                    '+f['name']+' = '+expression(table,f)+',' for f in tables[table]]
  out+=['                ))']
  for child,(parent,count,keycol) in CHILDREN.items():
   if parent!=table:continue
   out+=['                dao.delete'+child+'(recordId)','                for (index in 0 until '+str(count)+') {','                    val prefix = "'+child+'[$index]."','                    if (values.none { (key,value) -> key.startsWith(prefix) && key.substringAfterLast(\'.\') != '+quote(keycol)+' && value.isNotBlank() }) continue','                    dao.put'+child+'('+child+'Entity(']
   for f in tables[child]:
    n=f['name'];expr=expression(child,f)
    if n not in ['id','record_id']:
     expr=expr.replace(quote(n),'prefix + '+quote(n))
     if n==keycol:
      expr=('(index + 1).toLong()' if keycol!='anomaly_type' else 'listOf('+','.join(enum_type(child,f)+'.'+x for x in f['values'])+')[index]')
    out+=['                        '+n+' = '+expr+',']
   out+=['                    ))','                }']
  out+=['            }']
 out+=['        }','    }','    suspend fun read(dao: SchemaDao, type: FormType, recordId: String): Map<String,String> = buildMap {','        when(type) {']
 for table in FORMS:
  out+=['            FormType.'+table+' -> {','                dao.get'+table+'(recordId)?.let { row ->']
  for f in tables[table]:
   if f['name'] in ['id','record_id']:continue
   expr='row.'+f['name'];expr+='?.name' if f['type']=='ENUM' else ''
   out+=['                    put('+quote(f['name'])+', '+expr+'?.toString().orEmpty())']
  out+=['                }']
  for child,(parent,count,keycol) in CHILDREN.items():
   if parent!=table:continue
   out+=['                dao.get'+child+'(recordId).sortedBy { it.'+keycol+('.ordinal' if keycol=='anomaly_type' else '')+' }.forEach { row ->','                    val index = '+('row.'+keycol+'.ordinal' if keycol=='anomaly_type' else 'row.'+keycol+'.toInt() - 1')]
   for f in tables[child]:
    if f['name'] in ['id','record_id']:continue
    expr='row.'+f['name'];expr+=('.name' if f['required'] else '?.name') if f['type']=='ENUM' else ''
    out+=['                    put("'+child+'[$index].'+f['name']+'", '+expr+('?.toString().orEmpty()' if not f['required'] else '.toString()')+')']
   out+=['                }']
  out+=['            }']
 out+=['        }','    }','}'];write(KOTLIN/'infrastructure/persistence/repository/FormRows.kt','\n'.join(out)+'\n')
 out=['package com.sanad.app.infrastructure.persistence.database','','import androidx.room.*','import com.sanad.app.infrastructure.persistence.entity.*','import com.sanad.app.infrastructure.persistence.dao.SchemaDao','','@Database(entities = ['+', '.join(t+'Entity::class' for t in tables)+'], version = 4, exportSchema = true)','@TypeConverters(RecordImagesConverter::class)','abstract class SanadDatabase : RoomDatabase() {','    abstract fun schemaDao(): SchemaDao','}']
 write(KOTLIN/'infrastructure/persistence/database/SanadDatabase.kt','\n'.join(out)+'\n')
 for f in ['IMedicalRecordDao.kt','IPatientDao.kt']:(KOTLIN/'infrastructure/persistence/dao'/f).unlink(missing_ok=True)
 print('Generated 13 Room entities, typed enums/DAO, SQL and contract metadata from approved schema.')
if __name__=='__main__':generate()
